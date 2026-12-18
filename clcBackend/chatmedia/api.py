"""Chat media endpoints.

These are separate from the existing inbox, advocate and team-chat endpoints, so those keep
behaving exactly as before. All routes live under /api/chat-media/:

  GET  /api/chat-media/admin/conversations/<id>/            files for one inbox conversation
  POST /api/chat-media/admin/conversations/<id>/send/       send a file to the client on WhatsApp
  GET  /api/chat-media/advocate/matters/<id>/               files for one matter chat
  POST /api/chat-media/advocate/matters/<id>/send/          send a file from the matter chat
  GET  /api/chat-media/team/                                the advocate's own team-chat files
  POST /api/chat-media/team/send/                           file (+ optional text) to CLC
  GET  /api/chat-media/team/<advocate_id>/                  one advocate's team-chat files (CLC)
  POST /api/chat-media/team/<advocate_id>/send/             file from CLC to that advocate
  GET  /api/chat-media/files/<media_id>/?sig=...            the file itself (signed, no login header)

The file route uses a short-lived signed link because <img>, <audio> and <video> tags cannot send
the login token. Everything else uses the same portal roles as the existing endpoints.
"""
import hashlib
import logging
import os
import uuid
from urllib.parse import quote

from django.core import signing
from django.core.files.storage import default_storage
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.http import content_disposition_header
from rest_framework.response import Response

from accounts import advocate_api as advocate
from accounts.models import MemberRole, Membership, MembershipStatus
from accounts.permissions import admin_api, advocate_api, log_staff_action
from cases import team_chat
from cases.models import CaseAssignment, TeamMessage
from chatbot import whatsapp
from conversations import admin_api as inbox
from conversations.models import (Conversation, ConversationStatus, DeliveryStatus, Message, MsgDirection,
                                  MsgType)
from core.files import range_response
from core.models import ActorType

from . import outbound
from .common import base_mime, is_voice_note, kind_from_mime, safe_name
from .models import ChatMedia, MediaKind

log = logging.getLogger('chatmedia')

MAX_CAPTION = 1024
MAX_TEAM_FILE_MB = 25
LINK_SECONDS = 24 * 3600
_SIGNER = signing.TimestampSigner(salt='chatmedia.file')

# What WhatsApp accepts from the composer: MIME -> (kind, size limit in MB). Anything else gets a
# clear refusal instead of a Meta error the user cannot understand.
WHATSAPP_RULES = {
    'image/jpeg': (MediaKind.IMAGE, 5),
    'image/jpg': (MediaKind.IMAGE, 5),
    'image/png': (MediaKind.IMAGE, 5),
    'video/mp4': (MediaKind.VIDEO, 16),
    'video/3gpp': (MediaKind.VIDEO, 16),
    'audio/aac': (MediaKind.AUDIO, 16),
    'audio/mp4': (MediaKind.AUDIO, 16),
    'audio/x-m4a': (MediaKind.AUDIO, 16),
    'audio/mpeg': (MediaKind.AUDIO, 16),
    'audio/amr': (MediaKind.AUDIO, 16),
    'audio/ogg': (MediaKind.AUDIO, 16),
    'audio/opus': (MediaKind.AUDIO, 16),
    'application/pdf': (MediaKind.DOCUMENT, 100),
    'application/msword': (MediaKind.DOCUMENT, 100),
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': (MediaKind.DOCUMENT, 100),
    'application/vnd.ms-excel': (MediaKind.DOCUMENT, 100),
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': (MediaKind.DOCUMENT, 100),
    'application/vnd.ms-powerpoint': (MediaKind.DOCUMENT, 100),
    'application/vnd.openxmlformats-officedocument.presentationml.presentation': (MediaKind.DOCUMENT, 100),
    'text/plain': (MediaKind.DOCUMENT, 100),
}

NOT_SUPPORTED = {
    'audio/webm': 'WhatsApp does not accept WebM voice notes. Please record in OGG or MP4 format.',
    'video/quicktime': 'WhatsApp does not accept .mov videos. Please send an MP4 video.',
    'image/heic': 'WhatsApp does not accept HEIC photos. Please send a JPEG or PNG picture.',
    'image/heif': 'WhatsApp does not accept HEIF photos. Please send a JPEG or PNG picture.',
    'image/webp': 'WhatsApp accepts WebP only as a sticker, not as a picture here. Please send a JPEG or PNG picture.',
}

MSG_TYPE = {
    MediaKind.IMAGE: MsgType.IMAGE,
    MediaKind.VIDEO: MsgType.VIDEO,
    MediaKind.AUDIO: MsgType.AUDIO,
    MediaKind.DOCUMENT: MsgType.DOCUMENT,
}

TEAM_LABEL = {
    MediaKind.IMAGE: '[Picture]', MediaKind.VIDEO: '[Video]', MediaKind.AUDIO: '[Voice note]',
    MediaKind.DOCUMENT: '[Document]', MediaKind.STICKER: '[Sticker]', MediaKind.OTHER: '[File]',
}


# ---------------------------------------------------------------- links and JSON

def _signed(a, download=False):
    token = quote(_SIGNER.sign(str(a.id)), safe='')
    url = f'/api/chat-media/files/{a.id}/?sig={token}'
    return url + '&download=1' if download else url


def media_json(a):
    return {
        'id': str(a.id), 'kind': a.kind, 'file_name': a.file_name, 'mime_type': a.mime_type,
        'size_bytes': a.size_bytes, 'is_voice': a.is_voice, 'duration_seconds': a.duration_seconds,
        'width': a.width, 'height': a.height, 'caption': a.caption,
        'url': _signed(a), 'download_url': _signed(a, download=True), 'at': a.created_at,
    }


def _group(query):
    """{message id: [media, ...]} so the chat can attach files to the messages it already has."""
    out = {}
    for a in query.order_by('created_at'):
        out.setdefault(str(a.message_id or a.team_message_id), []).append(media_json(a))
    return out


def media_for_conversation(conversation_id):
    return _group(ChatMedia.objects.filter(message__conversation_id=conversation_id))


def media_for_team(advocate_id):
    return _group(ChatMedia.objects.filter(team_message__advocate_id=advocate_id))


# ---------------------------------------------------------------- storage and validation

def _store(upload, folder):
    name = safe_name(upload.name)
    key = f'{folder}/{timezone.now():%Y/%m}/{uuid.uuid4().hex}-{name}'
    saved = default_storage.save(key, upload)
    digest = hashlib.sha256()
    with default_storage.open(saved, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(chunk)
    return {
        'file_name': name, 'storage_key': saved,
        'size_bytes': default_storage.size(saved), 'sha256': digest.hexdigest(),
    }


def _check_whatsapp_file(upload):
    if upload is None:
        return None, 'Choose a picture, document, video or voice note to send.'
    if not upload.size:
        return None, 'That file is empty.'
    mime = base_mime(upload.content_type, upload.name)
    rule = WHATSAPP_RULES.get(mime)
    if rule is None:
        return None, NOT_SUPPORTED.get(mime) or (
            f'WhatsApp cannot send this type of file ({mime}). Send a JPEG or PNG picture, an MP4 '
            'video, a PDF/Word/Excel/PowerPoint document, or an OGG/MP4 voice note.')
    kind, limit = rule
    if upload.size > limit * 1024 * 1024:
        return None, f'That file is too big for WhatsApp. {kind.label} can be at most {limit} MB.'
    return (kind, mime), None


def _bad_whatsapp_audio(upload, mime, kind):
    """Reject MP4/M4A 'voice notes' that are actually video containers (e.g. vp09+Opus), which Meta
    accepts on upload but fails to deliver (131053). Voice-note only; other uploads unchanged."""
    if kind != MediaKind.AUDIO or base_mime(mime) not in ('audio/mp4', 'audio/x-m4a'):
        return None
    head = upload.read(262144)
    try:
        upload.seek(0)
    except Exception:
        return None
    if b'ftyp' not in head[:16]:
        return None
    if any(codec in head for codec in (b'vp09', b'av01', b'avc1', b'avc3', b'hev1', b'hvc1')):
        return ('This voice note is not a WhatsApp-compatible audio file (it contains video). '
                'Please record again, or send an OGG (Opus) or AAC (.m4a) voice note.')
    if b'mp4a' not in head:
        return ('This voice note is not in a WhatsApp-compatible format (missing AAC audio). '
                'Please record again, or send an OGG (Opus) or AAC (.m4a) voice note.')
    return None


def _ensure_file(a):
    """Fetch a client's file from Meta the first time somebody opens it, then keep our own copy."""
    if a.storage_key and default_storage.exists(a.storage_key):
        return True
    if not a.meta_media_id:
        return False
    info = whatsapp.download_media(a.meta_media_id, a.file_name or None)
    a.storage_key = info['storage_key']
    a.size_bytes = info['size_bytes']
    a.sha256 = info['sha256']
    a.mime_type = base_mime(info.get('mime_type'), a.file_name)
    a.save(update_fields=['storage_key', 'size_bytes', 'sha256', 'mime_type'])
    return True


# ---------------------------------------------------------------- sending to the client on WhatsApp

def _send_media(request, c, me):
    """Shared by the CLC inbox and the advocate matter chat. Returns (ChatMedia, error Response)."""
    upload = request.FILES.get('file')
    caption = (request.data.get('caption') or request.data.get('text') or '').strip()
    if upload is None:
        return None, Response({'detail': 'Choose a picture, document, video or voice note to send.'}, status=400)
    if len(caption) > MAX_CAPTION:
        return None, Response({'detail': f'A caption can be at most {MAX_CAPTION} characters.'}, status=400)
    if c.status == ConversationStatus.CLOSED:
        return None, Response({'detail': 'This conversation is closed.'}, status=409)
    test = inbox.is_test(c.client)
    to = (c.client.wa_id or (c.client.phone_e164 or '').lstrip('+')) if not test else None
    if not test:
        if not to:
            return None, Response({'detail': 'This client has no WhatsApp number.'}, status=409)
        if not inbox._window_open(c):
            return None, Response({
                'code': 'window_closed',
                'detail': "WhatsApp only lets us write freely within 24 hours of the client's last message. "
                          'It has been longer: wait for the client to write again.',
            }, status=409)
    checked, problem = _check_whatsapp_file(upload)
    if problem:
        return None, Response({'detail': problem}, status=400)
    kind, mime = checked
    audio_problem = _bad_whatsapp_audio(upload, mime, kind)
    if audio_problem:
        return None, Response({'detail': audio_problem}, status=400)

    if c.status != ConversationStatus.WITH_STAFF:  # sending takes the chat over, exactly like text
        inbox.take_over_chat(request, c, me)

    stored = _store(upload, 'chat-media')
    msg = Message.objects.create(
        conversation=c, direction=MsgDirection.OUTBOUND, sender_type=ActorType.STAFF, sent_as_membership=me,
        type=MSG_TYPE[kind], body=caption or None, payload={}, status=DeliveryStatus.QUEUED,
    )
    a = ChatMedia.objects.create(
        message=msg, uploaded_by=me, kind=kind, file_name=stored['file_name'], mime_type=mime,
        size_bytes=stored['size_bytes'], storage_key=stored['storage_key'], sha256=stored['sha256'],
        is_voice=kind == MediaKind.AUDIO and is_voice_note(mime), caption=caption,
    )

    if test:  # flow-builder test chat: nobody on WhatsApp to send to
        msg.status = DeliveryStatus.SENT
        msg.save(update_fields=['status'])
    else:
        payload = None
        try:
            media_id = outbound.upload(a)
            payload = outbound.payload(a, media_id, caption)
            wamid = whatsapp.send(to, payload)
            msg.provider_message_id, msg.status = wamid, DeliveryStatus.SENT
            msg.payload = {'meta': payload}
            msg.save(update_fields=['provider_message_id', 'status', 'payload'])
        except Exception as exc:  # gateway/token/network error: keep the record and tell the user why
            log.exception('WhatsApp media send failed')
            msg.status, msg.error_detail = DeliveryStatus.FAILED, str(exc)[:500]
            if payload:
                msg.payload = {'meta': payload}
            msg.save(update_fields=['status', 'error_detail', 'payload'])
            return a, Response({
                'detail': f'WhatsApp did not accept the file: {msg.error_detail}',
                'message': inbox.message_json(msg), 'media': media_json(a),
            }, status=502)

    log_staff_action(request, 'conversation', c.id, 'conversation.message_sent',
                     {'kind': kind, 'file': stored['file_name'], 'bytes': stored['size_bytes']})
    return a, None


# ---------------------------------------------------------------- CLC inbox endpoints

@admin_api(['GET'])
def admin_conversation_media(request, conversation_id):
    get_object_or_404(Conversation, id=conversation_id)
    return Response({'attachments': media_for_conversation(conversation_id)})


@admin_api(['POST'])
def admin_conversation_send(request, conversation_id):
    c = get_object_or_404(Conversation.objects.select_related('client'), id=conversation_id)
    a, error = _send_media(request, c, inbox._me(request))
    if error:
        return error
    return Response({
        'message': inbox.message_json(a.message), 'media': media_json(a),
        'conversation': inbox._detail(c.id), 'attachments': media_for_conversation(c.id),
    }, status=201)


# ---------------------------------------------------------------- advocate matter endpoints

@advocate_api(['GET'])
def advocate_matter_media(request, case_id):
    _, _, conversation = advocate._chat(request, case_id)
    if conversation is None:
        return Response({'attachments': {}})
    return Response({'attachments': media_for_conversation(conversation.id)})


@advocate_api(['POST'])
def advocate_matter_send(request, case_id):
    me, case, conversation, refused = advocate._writable_chat(request, case_id)
    if refused:
        return refused
    a, error = _send_media(request, conversation, me)
    if error:
        return error
    conversation.refresh_from_db()
    return Response({
        'detail': None, 'media': media_json(a),
        'chat': advocate._chat_json(case, conversation, me),
        'attachments': media_for_conversation(conversation.id),
    }, status=201)


# ---------------------------------------------------------------- team chat (CLC <-> advocate)

def _team_kind(upload):
    mime = base_mime(upload.content_type, upload.name)
    return kind_from_mime(mime, upload.name), mime


def _team_send(request, advocate, author):
    upload = request.FILES.get('file')
    body = (request.data.get('body') or request.data.get('caption') or '').strip()
    if not body and upload is None:
        return Response({'detail': 'Write a message first.'}, status=400)
    if len(body) > team_chat.MAX_LEN:
        return Response({'detail': f'A message can be at most {team_chat.MAX_LEN} characters.'}, status=400)
    if upload is not None and not upload.size:
        return Response({'detail': 'That file is empty.'}, status=400)
    if upload is not None and upload.size > MAX_TEAM_FILE_MB * 1024 * 1024:
        return Response({'detail': f'A file can be at most {MAX_TEAM_FILE_MB} MB.'}, status=400)

    case = None
    if request.data.get('case_id'):
        try:
            case_id = uuid.UUID(str(request.data['case_id']))
        except ValueError:
            return Response({'detail': 'Choose a matter from the list.'}, status=400)
        assignment = (CaseAssignment.objects.filter(advocate=advocate, ended_at__isnull=True, case_id=case_id)
                      .select_related('case').first())
        if assignment is None:
            return Response({'detail': 'That matter is not assigned to this advocate.'}, status=400)
        case = assignment.case

    msg = TeamMessage.objects.create(advocate=advocate, author=author, case=case, body=body)
    media = None
    if upload is not None:
        kind, mime = _team_kind(upload)
        stored = _store(upload, 'team-chat-files')
        media = ChatMedia.objects.create(
            team_message=msg, uploaded_by=author, kind=kind, file_name=stored['file_name'], mime_type=mime,
            size_bytes=stored['size_bytes'], storage_key=stored['storage_key'], sha256=stored['sha256'],
            is_voice=kind == MediaKind.AUDIO and is_voice_note(mime), caption=body,
        )

    preview = body or (TEAM_LABEL.get(media.kind, '[File]') if media else '')
    team_chat._bell(advocate, author, preview)
    team_chat._notify(advocate)
    thread = team_chat._thread(advocate, viewer_is_clc=author.id != advocate.id)
    thread['attachments'] = media_for_team(advocate.id)
    thread['media'] = media_json(media) if media else None
    return Response(thread, status=201)


@advocate_api(['GET'])
def advocate_team_media(request):
    me = team_chat._me(request)
    return Response({'attachments': media_for_team(me.id)})


@advocate_api(['POST'])
def advocate_team_send(request):
    me = team_chat._me(request)
    return _team_send(request, me, me)


@admin_api(['GET'])
def admin_team_media(request, advocate_id):
    get_object_or_404(Membership, id=advocate_id, role=MemberRole.ADVOCATE)
    return Response({'attachments': media_for_team(advocate_id)})


@admin_api(['POST'])
def admin_team_send(request, advocate_id):
    advocate = get_object_or_404(Membership.objects.select_related('user'), id=advocate_id, role=MemberRole.ADVOCATE)
    if advocate.status != MembershipStatus.ACTIVE:
        return Response({'detail': 'This advocate is no longer active.'}, status=409)
    return _team_send(request, advocate, team_chat._me(request))


# ---------------------------------------------------------------- serving the file itself

def file(request, media_id):
    try:
        value = _SIGNER.unsign(request.GET.get('sig') or '', max_age=LINK_SECONDS)
    except signing.BadSignature:
        raise Http404
    if value != str(media_id):
        raise Http404
    media = get_object_or_404(ChatMedia, id=media_id)
    try:
        ready = _ensure_file(media)
    except Exception:
        log.exception('Could not fetch media %s from Meta', media.id)
        ready = False
    if not ready:
        return HttpResponse('This file is no longer available from WhatsApp.', status=410,
                            content_type='text/plain; charset=utf-8')

    mime = media.mime_type or 'application/octet-stream'
    try:
        path = default_storage.path(media.storage_key)
    except (NotImplementedError, AttributeError, ValueError):  # S3-style storage has no local path
        path = None
    if path and os.path.exists(path):
        response = range_response(request, path, default_type=mime)
        response['Content-Type'] = mime
    else:
        with default_storage.open(media.storage_key, 'rb') as fh:
            response = HttpResponse(fh.read(), content_type=mime)

    inline = media.kind in (MediaKind.IMAGE, MediaKind.VIDEO, MediaKind.AUDIO, MediaKind.STICKER)
    inline = inline and request.GET.get('download') not in ('1', 'true', 'yes')
    response['Content-Disposition'] = content_disposition_header(not inline, media.file_name or 'file')
    return response
