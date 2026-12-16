import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone


class MediaKind(models.TextChoices):
    IMAGE = 'image', 'Picture'
    VIDEO = 'video', 'Video'
    AUDIO = 'audio', 'Audio'
    DOCUMENT = 'document', 'Document'
    STICKER = 'sticker', 'Sticker'
    OTHER = 'other', 'File'


class ChatMedia(models.Model):
    """One file in a chat, stored separately from the existing message tables.

    It belongs either to a WhatsApp/inbox Message or to a private CLC <-> advocate TeamMessage.
    Keeping this in its own table and app means the existing conversation and team-chat code keeps
    working exactly as before; the new endpoints read and write these rows.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey('conversations.Message', null=True, blank=True, on_delete=models.CASCADE, related_name='chat_media')
    team_message = models.ForeignKey('cases.TeamMessage', null=True, blank=True, on_delete=models.CASCADE, related_name='chat_media')
    uploaded_by = models.ForeignKey('accounts.Membership', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    kind = models.CharField(max_length=16, choices=MediaKind.choices)
    file_name = models.TextField()
    mime_type = models.TextField()
    size_bytes = models.BigIntegerField(default=0)  # 0 until a file sent by a client is fetched from Meta
    storage_key = models.TextField(blank=True, default='')
    sha256 = models.CharField(max_length=64, blank=True, default='')
    meta_media_id = models.TextField(null=True, blank=True)  # WhatsApp media id, used to fetch older inbound files on demand
    is_voice = models.BooleanField(default=False)
    duration_seconds = models.IntegerField(null=True, blank=True)
    width = models.IntegerField(null=True, blank=True)
    height = models.IntegerField(null=True, blank=True)
    caption = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'chat_media'
        indexes = [
            models.Index(fields=['message'], name='chat_media_by_message'),
            models.Index(fields=['team_message'], name='chat_media_by_team_message'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(Q(message__isnull=False, team_message__isnull=True)
                           | Q(message__isnull=True, team_message__isnull=False)),
                name='chat_media_one_target',
            ),
        ]

    def __str__(self):
        return f'{self.kind}: {self.file_name}'
