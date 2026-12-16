"""Additive recording of files clients send on WhatsApp.

The existing webhook still runs unchanged. These listeners run after the existing code saves the
Message (and, for case documents, the Document) and copy the file information into ChatMedia so the
new chat-media endpoints can show and serve it. Every listener is defensive: a problem here must
never stop a real WhatsApp message from being stored.
"""
import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from cases.models import Document
from conversations.models import Message, MsgDirection

from .common import base_mime, default_name, is_voice_note, kind_from_mime
from .models import ChatMedia, MediaKind

log = logging.getLogger('chatmedia')
MEDIA_META_TYPES = ('image', 'video', 'audio', 'document', 'sticker')


def _meta_file(payload):
    """Read the file fields of a raw Meta webhook message (the payload the inbox already stores)."""
    if not isinstance(payload, dict):
        return None
    meta_type = payload.get('type')
    if meta_type not in MEDIA_META_TYPES:
        return None
    data = payload.get(meta_type)
    if not isinstance(data, dict) or not data.get('id'):
        return None
    mime = base_mime(data.get('mime_type'), data.get('filename'))
    kind = kind_from_mime(mime, data.get('filename'), meta_type=meta_type)
    return {
        'kind': kind,
        'file_name': (data.get('filename') or default_name(kind, mime, str(data['id'])))[:200],
        'mime_type': mime,
        'meta_media_id': str(data['id']),
        'sha256': (data.get('sha256') or '')[:64],
        'caption': (data.get('caption') or '').strip()[:4000],
        'is_voice': kind == MediaKind.AUDIO and (bool(data.get('voice')) or is_voice_note(mime)),
    }


@receiver(post_save, sender=Message)
def record_inbound_media(sender, instance, created, raw=False, **kwargs):
    if raw or not created or instance.direction != MsgDirection.INBOUND:
        return
    try:
        meta = _meta_file(instance.payload)
        if meta is None:
            return
        meta['caption'] = (meta['caption'] or (instance.body or '')).strip()[:4000]
        # The file is fetched from Meta on the first view (see api.file), so the webhook stays quick
        # and is never made to depend on this app.
        ChatMedia.objects.get_or_create(message=instance, defaults=meta)
    except Exception:
        log.exception('Could not record inbound media for message %s', instance.id)


@receiver(post_save, sender=Document)
def record_saved_document(sender, instance, created, raw=False, **kwargs):
    """When the existing webhook already saved the file as a case Document, reuse that local copy."""
    if raw or not created or not instance.message_id:
        return
    try:
        kind = kind_from_mime(instance.mime_type, instance.file_name)
        mime = base_mime(instance.mime_type, instance.file_name)
        media = ChatMedia.objects.filter(message_id=instance.message_id).first()
        if media is None:
            ChatMedia.objects.create(
                message_id=instance.message_id, kind=kind, file_name=instance.file_name, mime_type=mime,
                size_bytes=instance.size_bytes, storage_key=instance.storage_key, sha256=instance.sha256,
                is_voice=kind == MediaKind.AUDIO and is_voice_note(mime),
            )
        else:  # the Message listener made a placeholder moments ago: give it the stored file
            media.kind, media.file_name, media.mime_type = kind, instance.file_name, mime
            media.size_bytes, media.storage_key, media.sha256 = instance.size_bytes, instance.storage_key, instance.sha256
            media.is_voice = media.is_voice or (kind == MediaKind.AUDIO and is_voice_note(mime))
            media.save(update_fields=['kind', 'file_name', 'mime_type', 'size_bytes', 'storage_key', 'sha256', 'is_voice'])
    except Exception:
        log.exception('Could not record document media for message %s', instance.message_id)
