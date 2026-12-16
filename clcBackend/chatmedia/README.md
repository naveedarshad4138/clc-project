# Chat media API

A separate, additive app. It does **not** change the existing inbox, advocate matter-chat or
team-chat endpoints. All routes are under `/api/chat-media/`.

## What it stores

`ChatMedia` rows point at either a normal conversation `Message` or a private `TeamMessage` and keep
the file metadata (kind, name, MIME type, size, storage key, SHA-256, voice flag, caption).

The app also listens to the existing WhatsApp webhook with two `post_save` signals:

* a **Message** whose raw Meta payload contains `image`, `document`, `audio`, `video` or `sticker` is
  recorded as chat media. The file is fetched from Meta the first time someone opens it.
* a **Document** that the existing webhook saves on a case updates that record with the local copy,
  so the file is not downloaded a second time.

The listeners never block the webhook: errors are logged and ignored.

For files that arrived before this app was installed, run once:

```
python manage.py backfill_chat_media
```

It reads the raw Meta payloads already stored on old messages and creates the same rows; where the
old webhook saved a case `Document`, that local file is reused.

## Roles

Same portal roles and JWT as the rest of the portal:

* `admin/...` routes require a **CLC Admin** token.
* `advocate/...` routes require an **Advocate** token and only ever reach the advocate's own matters.
* `team/` routes: an advocate sees only their own thread; a CLC Admin can address one advocate.
* `files/...` needs no header; it uses a signed link valid for 24 hours.

## Inbox (CLC Admin)

```
GET  /api/chat-media/admin/conversations/<conversation_id>/
POST /api/chat-media/admin/conversations/<conversation_id>/send/
```

`POST` is `multipart/form-data`:

| field     | required | notes |
|-----------|----------|-------|
| `file`    | yes      | picture, document, video or voice note |
| `caption` | no       | max 1024 characters (also accepted as `text`) |

The response is:

```json
{
  "message": { "...existing message shape..." },
  "media": { "...one media row..." },
  "conversation": { "...existing conversation detail shape..." },
  "attachments": { "<message id>": [ { "...media row..." } ] }
}
```

If WhatsApp refuses the file the endpoint returns `502` with `detail`, and the message is kept as
`failed` (the same behaviour as a failed text message). A closed 24-hour window returns `409` with
`"code": "window_closed"`. Flow-builder test conversations store the file locally and skip Meta.

## Advocate matter chat

```
GET  /api/chat-media/advocate/matters/<case_id>/
POST /api/chat-media/advocate/matters/<case_id>/send/
```

Same multipart fields as the inbox. The success response is:

```json
{
  "detail": null,
  "media": { "...one media row..." },
  "chat": { "...existing advocate chat shape..." },
  "attachments": { "<message id>": [ { "...media row..." } ] }
}
```

Only a matter currently assigned to the advocate is reachable (`404` otherwise). The usual matter
rules still apply: work must be started (`409`), the chat must not be closed (`409`), and the
24-hour window must be open (`409`, `code: window_closed`).

## Team chat (CLC <-> advocate)

```
GET  /api/chat-media/team/                    (advocate: own thread)
POST /api/chat-media/team/send/               (advocate: own thread)
GET  /api/chat-media/team/<advocate_id>/      (CLC Admin)
POST /api/chat-media/team/<advocate_id>/send/ (CLC Admin)
```

`POST` is `multipart/form-data`: `file` (optional, max 25 MB), `body` (optional when a file is
present), and `case_id` (optional, must be a matter assigned to that advocate). A file on its own is
a valid message.

The response is the existing team-thread object plus:

* `attachments`: `{ "<team message id>": [ media... ] }`
* `media`: the file just sent (or `null`)

## Media row

```json
{
  "id": "uuid",
  "kind": "image | video | audio | document | sticker | other",
  "file_name": "plot.png",
  "mime_type": "image/png",
  "size_bytes": 12345,
  "is_voice": false,
  "duration_seconds": null,
  "width": null,
  "height": null,
  "caption": "See the plot",
  "url": "/api/chat-media/files/<id>/?sig=...",
  "download_url": "/api/chat-media/files/<id>/?sig=...&download=1",
  "at": "2026-12-09T18:55:00Z"
}
```

* `url` is inline for pictures, video, audio and stickers, and an attachment for documents.
* `download_url` is always an attachment.
* Both links are header-free and expire after 24 hours, so `<img>`, `<audio>` and `<video>` work.
* Pictures, audio and video are streamed with HTTP Range support, so seeking works.
* A file that WhatsApp still has but the server has not downloaded yet is fetched on first open. If
  Meta no longer has it (older than its 30-day media retention) the route answers `410`.

## Accepted outbound formats

| kind | MIME types | limit |
|------|------------|-------|
| picture | `image/jpeg`, `image/png` | 5 MB |
| video | `video/mp4`, `video/3gpp` | 16 MB |
| voice/audio | `audio/aac`, `audio/mp4`, `audio/x-m4a`, `audio/mpeg`, `audio/amr`, `audio/ogg`, `audio/opus` | 16 MB |
| document | PDF, Word (`.doc`, `.docx`), Excel (`.xls`, `.xlsx`), PowerPoint (`.ppt`, `.pptx`), plain text | 100 MB |

Anything else gets a readable `400` instead of a Meta error. In particular WebM voice notes, `.mov`
video, HEIC/HEIF photos and WebP pictures are refused with a specific message. There is no
transcoding in this project, so the frontend should only offer voice recording when the browser can
produce OGG/Opus or MP4/AAC.
