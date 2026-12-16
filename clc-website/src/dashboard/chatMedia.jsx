// Chat media shared by the inbox, the advocate WhatsApp chat and the team chat.
// Files are sent to the separate /api/chat-media/ endpoints, so the existing chat calls are unchanged.
import { useEffect, useRef, useState } from 'react'
import {
  CircleAlert, Download, FaceSlightlySmiling, FileText, Image as ImageIcon, Mic, Paperclip, Square, Video as VideoIcon, X,
} from 'lucide-react'

/* What each side accepts. WhatsApp only takes these formats (the server re-checks and refuses others). */
export const WHATSAPP_FILES = [
  'image/jpeg', 'image/png', 'video/mp4', 'video/3gpp',
  'audio/aac', 'audio/mp4', 'audio/mpeg', 'audio/amr', 'audio/ogg', 'audio/opus',
  'application/pdf', 'application/msword', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'application/vnd.ms-excel', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  'application/vnd.ms-powerpoint', 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  'text/plain',
].join(',')

// The team chat is private to the portal, so it accepts any picture, video, audio or office file.
export const TEAM_FILES = 'image/*,video/*,audio/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt'

export const EMOJIS = [
  '😀', '😁', '😂', '🤣', '😊', '😍', '😘', '😎', '🤔', '😅',
  '🙏', '👍', '👎', '👏', '🙌', '💪', '👋', '🤝', '❤️', '🔥',
  '✅', '❌', '⚠️', '📌', '📎', '📄', '📞', '📧', '📅', '⏰',
  '💰', '⚖️', '🏛️', '💼', '🎉', '😢', '😡', '👀', '🚀', '💡',
]

export const sizeText = (b) => {
  if (!b) return '—'
  if (b >= 1048576) return `${(b / 1048576).toFixed(1)} MB`
  return `${Math.max(1, Math.round(b / 1024))} KB`
}

const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

/* The files attached to one message, keyed by its id in the `attachments` map the API returns. */
export function mediaList(attachments, id) {
  const list = attachments?.[String(id)]
  return Array.isArray(list) ? list : []
}

/* A download control for every kind of file: pictures, video and audio keep their player inline. */
function DownloadButton({ m, floating }) {
  const href = m.download_url || m.url
  if (!href) return null
  return (
    <a className={floating ? 'cm-dl cm-dl-float' : 'cm-dl'} href={href} download={m.file_name || 'file'}
      title={`Download ${m.file_name || 'file'}`} aria-label={`Download ${m.file_name || 'file'}`}>
      <Download size={14} /><span>Download</span>
    </a>
  )
}

function MediaItem({ m }) {
  if (!m) return null
  if (m.kind === 'image' || m.kind === 'sticker') {
    return (
      <div className="cm-shot">
        <a className="cm-img" href={m.url} target="_blank" rel="noreferrer" title={m.file_name || 'Picture'}>
          <img src={m.url} alt={m.file_name || 'Picture'} loading="lazy" onError={(e) => { e.currentTarget.classList.add('cm-broken') }} />
        </a>
        <DownloadButton m={m} floating />
      </div>
    )
  }
  if (m.kind === 'video') {
    return (
      <div className="cm-shot">
        <video className="cm-video" src={m.url} controls playsInline preload="metadata" />
        <DownloadButton m={m} floating />
      </div>
    )
  }
  if (m.kind === 'audio') {
    return (
      <div className="cm-audio">
        <div className="cm-audio-head">
          <span className="cm-audio-label"><Mic size={13} /> {m.is_voice ? 'Voice note' : 'Audio'}</span>
          <DownloadButton m={m} />
        </div>
        <audio src={m.url} controls preload="metadata" />
      </div>
    )
  }
  return (
    <a className="cm-doc" href={m.download_url || m.url} target="_blank" rel="noreferrer" download={m.file_name || 'file'}
      title={`Download ${m.file_name || 'file'}`}>
      <FileText size={18} />
      <span><strong>{m.file_name || 'File'}</strong><small>{sizeText(m.size_bytes)}</small></span>
      <span className="cm-doc-dl"><Download size={14} /> Download</span>
    </a>
  )
}

export function ChatMedia({ attachments, id }) {
  const list = mediaList(attachments, id)
  if (!list.length) return null
  return <div className="cm-files">{list.map((m) => <MediaItem key={m.id} m={m} />)}</div>
}

/* ---------------------------------------------------------------- emoji */

function EmojiPicker({ onPick, disabled }) {
  const [open, setOpen] = useState(false)
  const box = useRef(null)

  useEffect(() => {
    if (!open) return
    const away = (e) => { if (!box.current?.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [open])

  return (
    <span className="cm-pop" ref={box}>
      <button type="button" className="cm-tool" title="Emoji" aria-label="Emoji" disabled={disabled} onClick={() => setOpen((v) => !v)}>
        <FaceSlightlySmiling size={18} />
      </button>
      {open && (
        <span className="cm-emoji" role="dialog" aria-label="Choose an emoji">
          {EMOJIS.map((e) => <button type="button" key={e} onClick={() => { onPick(e); setOpen(false) }}>{e}</button>)}
        </span>
      )}
    </span>
  )
}

/* ---------------------------------------------------------------- voice recording */

const WHATSAPP_VOICE = ['audio/ogg;codecs=opus', 'audio/ogg', 'audio/mp4', 'audio/aac']
const TEAM_VOICE = ['audio/ogg;codecs=opus', 'audio/ogg', 'audio/mp4', 'audio/webm;codecs=opus', 'audio/webm']
const VOICE_EXT = { 'audio/ogg': 'ogg', 'audio/mp4': 'm4a', 'audio/aac': 'aac', 'audio/webm': 'webm' }

function supportedVoice(whatsapp) {
  if (typeof MediaRecorder === 'undefined') return null
  const list = whatsapp ? WHATSAPP_VOICE : TEAM_VOICE
  return list.find((t) => (MediaRecorder.isTypeSupported ? MediaRecorder.isTypeSupported(t) : false)) || null
}

function useVoiceRecorder({ whatsapp, onFile }) {
  const [recording, setRecording] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [error, setError] = useState('')
  const recorder = useRef(null)
  const chunks = useRef([])
  const timer = useRef(null)
  const stream = useRef(null)
  const dropped = useRef(false)
  const type = supportedVoice(whatsapp)

  const stopTracks = () => {
    clearInterval(timer.current)
    timer.current = null
    stream.current?.getTracks().forEach((t) => t.stop())
    stream.current = null
  }
  useEffect(() => () => { dropped.current = true; try { recorder.current?.stop() } catch { /* already stopped */ } stopTracks() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const start = async () => {
    setError('')
    if (!type) {
      setError(whatsapp
        ? 'This browser cannot record a voice note in a format WhatsApp accepts (OGG or MP4). Please attach an audio file instead.'
        : 'This browser cannot record audio.')
      return
    }
    if (!navigator.mediaDevices?.getUserMedia) { setError('Voice recording is not available in this browser.'); return }
    try {
      const mic = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.current = mic
      const rec = new MediaRecorder(mic, { mimeType: type })
      chunks.current = []
      dropped.current = false
      rec.ondataavailable = (e) => { if (e.data?.size) chunks.current.push(e.data) }
      rec.onstop = () => {
        stopTracks()
        setRecording(false)
        setSeconds(0)
        if (dropped.current) return
        const base = type.split(';')[0]
        const blob = new Blob(chunks.current, { type: base })
        if (!blob.size) { setError('The recording was empty. Please try again.'); return }
        onFile(new File([blob], `voice-note-${Date.now()}.${VOICE_EXT[base] || 'ogg'}`, { type: base }))
      }
      rec.start()
      recorder.current = rec
      setRecording(true)
      setSeconds(0)
      timer.current = setInterval(() => setSeconds((s) => s + 1), 1000)
    } catch {
      stopTracks()
      setError('The microphone could not be opened. Allow microphone access and try again.')
    }
  }
  const stop = () => { try { recorder.current?.stop() } catch { /* already stopped */ } }
  const cancel = () => { dropped.current = true; stop(); setError('') }

  return { recording, seconds, error, start, stop, cancel, supported: !!type, clearError: () => setError('') }
}

/* ---------------------------------------------------------------- composer extras */

const kindOf = (f) => {
  const t = f?.type || ''
  if (t.startsWith('image/')) return 'image'
  if (t.startsWith('video/')) return 'video'
  if (t.startsWith('audio/')) return 'audio'
  return 'document'
}
const KIND_LABEL = { image: 'Picture', video: 'Video', audio: 'Audio', document: 'Document' }
const KIND_ICON = { image: ImageIcon, video: VideoIcon, audio: Mic, document: FileText }

/* The attach, emoji and voice buttons plus the pending file. Drop it inside the compose form. */
export function ComposerTools({ file, onFile, onClear, onEmoji, whatsapp, disabled, hint, progress }) {
  const input = useRef(null)
  const rec = useVoiceRecorder({ whatsapp, onFile })
  const error = rec.error
  const kind = kindOf(file)
  const Icon = KIND_ICON[kind]
  const [preview, setPreview] = useState('')
  const locked = disabled || progress != null

  // A local preview of the chosen picture, video or voice note before it is sent.
  useEffect(() => {
    if (!file || kind === 'document') { setPreview(''); return }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file, kind])

  return (
    <>
      <div className="cm-tools">
        <button type="button" className="cm-tool" title="Attach a picture, document, video or audio file"
          aria-label="Attach a file" disabled={locked || rec.recording} onClick={() => input.current?.click()}>
          <Paperclip size={18} />
        </button>
        <input ref={input} className="cm-input" type="file" accept={whatsapp ? WHATSAPP_FILES : TEAM_FILES}
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onFile(f) }} />
        <EmojiPicker onPick={onEmoji} disabled={locked || rec.recording} />
        {rec.supported && (rec.recording ? (
          <>
            <button type="button" className="cm-tool cm-rec-stop" title="Stop and attach the voice note" onClick={rec.stop}><Square size={14} fill="currentColor" /></button>
            <button type="button" className="cm-tool" title="Cancel the recording" onClick={rec.cancel}><X size={16} /></button>
            <span className="cm-rec"><i /> {clock(rec.seconds)}</span>
          </>
        ) : (
          <button type="button" className="cm-tool" title="Record a voice note" aria-label="Record a voice note"
            disabled={locked || !!file} onClick={rec.start}><Mic size={18} /></button>
        ))}
        {hint && !file && <span className="cm-hint">{hint}</span>}
      </div>

      {file && (
        <div className={`cm-pending ${progress != null ? 'is-uploading' : ''}`}>
          {kind === 'image' && preview && <img className="cm-pending-thumb" src={preview} alt="" />}
          {kind === 'video' && preview && <video className="cm-pending-thumb" src={preview} muted playsInline preload="metadata" />}
          <div className="cm-pending-info">
            <strong title={file.name}><Icon size={14} /> {file.name}</strong>
            <small>{KIND_LABEL[kind]} · {sizeText(file.size)}</small>
            {kind === 'audio' && preview && <audio className="cm-pending-audio" src={preview} controls preload="metadata" />}
          </div>
          {progress == null && (
            <button type="button" className="cm-remove" aria-label="Remove the attached file" title="Remove" onClick={onClear}><X size={14} /></button>
          )}
        </div>
      )}

      {progress != null && (
        <div className="cm-upload" role="status" aria-live="polite">
          <span>{progress < 0.999 ? `Uploading ${Math.round(progress * 100)}%` : 'Sending…'}</span>
          <span className="cm-bar"><i style={{ width: `${Math.max(4, Math.round(progress * 100))}%` }} /></span>
        </div>
      )}

      {error && <p className="cm-error"><CircleAlert size={14} /> {error}</p>}
    </>
  )
}
