"""Uploading composer files to Meta and building WhatsApp media messages.

We deliberately do not touch `chatbot.whatsapp`: its existing send/download code stays as it was.
These helpers only add the media upload call the WhatsApp Cloud API needs before a media message.
"""
import requests
from django.conf import settings
from django.core.files.storage import default_storage

from chatbot import waconfig
from chatbot.whatsapp import MetaError

from .models import MediaKind


def upload(media):
    """Upload one stored ChatMedia file to Meta and return its media id."""
    url = (f'{settings.GRAPH_BASE_URL}/{waconfig.get("api_version")}/'
           f'{waconfig.get("phone_number_id")}/media')
    with default_storage.open(media.storage_key, 'rb') as fh:
        res = requests.post(
            url,
            headers={'Authorization': f'Bearer {waconfig.get("access_token")}'},
            timeout=180,
            data={'messaging_product': 'whatsapp', 'type': media.mime_type},
            files={'file': (media.file_name, fh, media.mime_type)},
        )
    data = res.json() if res.content else {}
    if not res.ok:
        raise MetaError(f"Meta media upload {res.status_code}: {data.get('error', {}).get('message', 'unknown error')}")
    if not data.get('id'):
        raise MetaError('Meta media upload did not return a media id.')
    return data['id']


def payload(media, media_id, caption=''):
    """The WhatsApp message body for a picture, document, video or voice note."""
    kind = media.kind
    body = {'id': media_id}
    if kind == MediaKind.DOCUMENT:
        body['filename'] = media.file_name
    if caption and kind in (MediaKind.IMAGE, MediaKind.VIDEO, MediaKind.DOCUMENT):
        body['caption'] = caption[:1024]
    return {'type': kind, kind: body}
