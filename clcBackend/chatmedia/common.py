"""Small MIME and file-name helpers shared by the endpoints and the inbound recorder."""
import mimetypes
import os

from .models import MediaKind

# WhatsApp does not tell the webhook a useful file name for pictures, voice notes or video.
EXT_BY_MIME = {
    'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp',
    'video/mp4': 'mp4', 'video/3gpp': '3gp',
    'audio/aac': 'aac', 'audio/mp4': 'm4a', 'audio/mpeg': 'mp3', 'audio/amr': 'amr',
    'audio/ogg': 'ogg', 'audio/opus': 'opus', 'audio/webm': 'webm',
    'application/pdf': 'pdf', 'application/msword': 'doc',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
    'application/vnd.ms-excel': 'xls',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx',
    'application/vnd.ms-powerpoint': 'ppt',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'pptx',
    'text/plain': 'txt',
}

KIND_BY_META_TYPE = {
    'image': MediaKind.IMAGE, 'video': MediaKind.VIDEO, 'audio': MediaKind.AUDIO,
    'document': MediaKind.DOCUMENT, 'sticker': MediaKind.STICKER,
}


def base_mime(content_type, name=None):
    """`audio/ogg; codecs=opus` -> `audio/ogg`; a missing browser type falls back to the file name."""
    mime = (content_type or '').split(';')[0].strip().lower()
    if (not mime or mime == 'application/octet-stream') and name:
        mime = (mimetypes.guess_type(name)[0] or '').lower()
    return mime or 'application/octet-stream'


def extension_for(mime, name=None):
    mime = base_mime(mime, name)
    if mime in EXT_BY_MIME:
        return EXT_BY_MIME[mime]
    if name and '.' in name:
        ext = name.rsplit('.', 1)[-1].lower()
        if ext.isalnum() and len(ext) <= 8:
            return ext
    return (mimetypes.guess_extension(mime) or '.bin').lstrip('.')


def kind_from_mime(mime, name=None, meta_type=None):
    if meta_type in KIND_BY_META_TYPE:
        return KIND_BY_META_TYPE[meta_type]
    mime = base_mime(mime, name)
    if mime.startswith('image/'):
        return MediaKind.IMAGE
    if mime.startswith('video/'):
        return MediaKind.VIDEO
    if mime.startswith('audio/'):
        return MediaKind.AUDIO
    if mime in ('application/octet-stream', ''):
        return MediaKind.OTHER
    return MediaKind.DOCUMENT


def is_voice_note(mime):
    return base_mime(mime) in ('audio/ogg', 'audio/opus')


def safe_name(name, fallback='file'):
    """Keep the name readable but stop it from escaping the storage folder."""
    name = os.path.basename((name or '').replace('\\', '/')).strip() or fallback
    cleaned = ''.join(ch for ch in name if ch.isalnum() or ch in ' ._-()[]').strip(' .')
    return (cleaned or fallback)[:180]


def default_name(kind, mime, media_id=''):
    ext = extension_for(mime)
    if kind == MediaKind.IMAGE:
        return f'photo-{media_id[:12] or "chat"}.{ext}'
    if kind == MediaKind.VIDEO:
        return f'video-{media_id[:12] or "chat"}.{ext}'
    if kind == MediaKind.AUDIO:
        return f'voice-note-{media_id[:12] or "chat"}.{ext}'
    if kind == MediaKind.STICKER:
        return f'sticker-{media_id[:12] or "chat"}.{ext}'
    return f'file-{media_id[:12] or "chat"}.{ext}'
