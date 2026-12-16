"""One-time backfill for files that arrived before the chatmedia app was installed.

New messages are recorded automatically by chatmedia.signals; this command reads the raw Meta
payload already stored on old messages and creates the same ChatMedia rows. Where the old webhook
also saved a case Document, the stored file is reused (no download needed).
"""
from django.core.management.base import BaseCommand

from cases.models import Document
from conversations.models import Message, MsgDirection

from chatmedia.common import base_mime, is_voice_note, kind_from_mime
from chatmedia.models import ChatMedia
from chatmedia.signals import _meta_file


class Command(BaseCommand):
    help = 'Create chat-media rows for pictures, documents, audio, video and stickers that arrived before the app was installed.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Only report how many messages would be recorded.')

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        already = set(ChatMedia.objects.filter(message__isnull=False).values_list('message_id', flat=True))
        messages = (Message.objects.filter(direction=MsgDirection.INBOUND).exclude(payload={})
                    .order_by('created_at'))
        made = skipped = 0
        for message in messages.iterator(chunk_size=500):
            if message.id in already:
                skipped += 1
                continue
            media = _meta_file(message.payload)
            if media is None:
                continue
            media['caption'] = (media['caption'] or (message.body or '')).strip()[:4000]
            document = Document.objects.filter(message_id=message.id).first()
            if document is not None:  # the old webhook already saved a local copy on the case
                media.update({
                    'kind': kind_from_mime(document.mime_type, document.file_name),
                    'file_name': document.file_name, 'mime_type': base_mime(document.mime_type, document.file_name),
                    'size_bytes': document.size_bytes, 'storage_key': document.storage_key,
                    'sha256': document.sha256,
                    'is_voice': is_voice_note(document.mime_type),
                })
            if not dry_run:
                _, created = ChatMedia.objects.get_or_create(message=message, defaults=media)
                made += int(created)
            else:
                made += 1
        if dry_run:
            self.stdout.write(f'Would record {made} file(s).')
        else:
            self.stdout.write(self.style.SUCCESS(f'Recorded {made} file(s); {skipped} already recorded.'))
