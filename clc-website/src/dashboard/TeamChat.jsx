import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft, CircleAlert, Loader2, Lock, MessageCircle, Send, UserRound } from 'lucide-react'
import { api, upload } from './api.js'
import { ChatMedia, ComposerTools } from './chatMedia.jsx'
import { useLiveChat } from './liveChat.js'

/* Private chat between CLC and one advocate. One thread per advocate; only the two sides can read it. */

const when = (d) => {
  const x = new Date(d)
  return x.toDateString() === new Date().toDateString() ? x.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : x.toLocaleDateString([], { day: 'numeric', month: 'short' })
}

/* CLC Admin: every advocate on the left, the chat with the chosen one on the right. */
export function AdminTeamChat() {
  const [selected, setSelected] = useState(null)
  const [list, setList] = useState(null)
  const [error, setError] = useState('')
  const [q, setQ] = useState('')
  const [bump, setBump] = useState(0) // changes when the open chat should reload

  const loadList = useCallback(() => api('admin/team-chat/').then((r) => { setList(r); setError('') }).catch((e) => setError(e.message)), [])
  const live = useLiveChat((m) => { loadList(); if (!m || m.advocate === selected) setBump((b) => b + 1) })
  useEffect(() => {
    loadList()
    const t = setInterval(loadList, live ? 60000 : 8000)
    return () => clearInterval(t)
  }, [loadList, live])

  const shown = (list || []).filter((a) => `${a.name} ${a.firm}`.toLowerCase().includes(q.trim().toLowerCase()))

  return (
    <div className={`inb ${selected ? 'has-thread' : ''}`}>
      <aside className="inb-list">
        <header>
          <h1>Team chat</h1>
          <input className="inb-search" placeholder="Search advocates" value={q} onChange={(e) => setQ(e.target.value)} />
        </header>
        <div className="inb-rows">
          {!list && !error && <div className="fb-center-inline"><Loader2 className="spin" /></div>}
          {error && <p className="fb-error"><CircleAlert size={16} /> {error}</p>}
          {list && shown.length === 0 && <p className="fb-muted inb-empty">No advocates found.</p>}
          {shown.map((a) => (
            <button key={a.id} className={`inb-row ${selected === a.id ? 'on' : ''}`} onClick={() => setSelected(a.id)}>
              <span className="inb-ava"><UserRound size={18} /></span>
              <span className="inb-main">
                <strong>{a.name}</strong>
                <small>{a.last_message || a.firm}</small>
              </span>
              <span className="inb-meta">
                {a.last_at && <small>{when(a.last_at)}</small>}
                {a.unread > 0 && <b className="tc-unread">{a.unread}</b>}
              </span>
            </button>
          ))}
        </div>
      </aside>

      <section className="inb-thread">
        {selected
          ? <Thread key={selected} path={`admin/team-chat/${selected}/`} mediaPath={`chat-media/team/${selected}/`} viewer="clc" live={live} bump={bump} onChanged={loadList} onBack={() => setSelected(null)} />
          : <div className="inb-none"><MessageCircle size={34} /><p>Choose an advocate to chat with them privately. Only you and that advocate can read the chat.</p></div>}
      </section>
    </div>
  )
}

/* Advocate: the one private chat with CLC. */
export function AdvocateTeamChat() {
  const [bump, setBump] = useState(0)
  const live = useLiveChat(() => setBump((b) => b + 1))
  return (
    <div className="inb has-thread tc-solo">
      <section className="inb-thread"><Thread path="advocate/team-chat/" mediaPath="chat-media/team/" viewer="advocate" live={live} bump={bump} /></section>
    </div>
  )
}

function Thread({ path, mediaPath, viewer, live, bump, onChanged, onBack }) {
  const clc = viewer === 'clc'
  const [t, setT] = useState(null)
  const [error, setError] = useState('')
  const [text, setText] = useState('')
  const [file, setFile] = useState(null)
  const [attachments, setAttachments] = useState({})
  const [caseId, setCaseId] = useState('')
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState(null)
  const end = useRef(null)
  const count = useRef(0)
  const first = useRef(true)

  const load = useCallback(() => api(path).then((d) => {
    setT(d)
    setError('')
    if (first.current) { first.current = false; onChanged?.() } // opening the chat reads it, so the list's unread count drops
  }).catch((e) => setError(e.message)), [path]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    load()
    const id = setInterval(load, live ? 60000 : 4000)
    return () => clearInterval(id)
  }, [load, live, bump])

  // Team-chat files also use the separate media endpoints; the messages call above stays as it is.
  useEffect(() => {
    if (!mediaPath) return
    let alive = true
    const loadMedia = () => api(mediaPath).then((d) => { if (alive) setAttachments(d.attachments || {}) }).catch(() => {})
    loadMedia()
    const id = setInterval(loadMedia, live ? 60000 : 8000)
    return () => { alive = false; clearInterval(id) }
  }, [mediaPath, live, bump])

  useEffect(() => {
    if (t && t.messages.length !== count.current) { count.current = t.messages.length; end.current?.scrollIntoView({ block: 'end' }) }
  }, [t])

  const send = async (e) => {
    e?.preventDefault()
    const body = text.trim()
    if ((!body && !file) || busy) return
    setBusy(true)
    setError('')
    try {
      if (file) {
        const form = new FormData()
        form.append('file', file)
        if (body) form.append('body', body)
        if (caseId) form.append('case_id', caseId)
        const res = await upload(`${mediaPath}send/`, form, setProgress)
        setT(res)
        setAttachments(res.attachments || {})
      } else {
        setT(await api(path, { method: 'POST', body: { body: text, case_id: caseId || undefined } }))
      }
      setText('')
      setFile(null)
      setCaseId('')
      onChanged?.()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
      setProgress(null)
    }
  }

  if (!t) return <div className="inb-none">{error ? <p className="fb-error"><CircleAlert size={16} /> {error}</p> : <Loader2 className="spin" />}</div>

  return (
    <>
      <header className="inb-head">
        {onBack && <button className="inb-back" onClick={onBack} aria-label="Back to the list"><ArrowLeft size={18} /></button>}
        <span className="inb-ava lg"><UserRound size={20} /></span>
        <div className="inb-who">
          <strong>{clc ? t.advocate.name : 'CLC team'}</strong>
          <small>{clc ? t.advocate.firm : 'Private chat with CLC'}</small>
        </div>
        <span className="tc-private"><Lock size={13} /> {clc ? `Only you and ${t.advocate.name} can read this` : 'Only you and CLC can read this'}</span>
      </header>

      <div className="inb-msgs">
        {t.messages.length === 0 && <p className="fb-muted inb-empty">No messages yet. {clc ? 'Say hello.' : 'Write to CLC below.'}</p>}
        {t.messages.map((m) => {
          const mine = clc ? m.from_clc : !m.from_clc
          const href = m.case_id && (clc ? `/app/admin/matters/${m.case_id}` : `/app/advocate/matters/${m.case_id}`)
          return (
            <div key={m.id} className={`inb-msg ${mine ? 'out staff' : 'in'}`}>
              <small>{mine ? 'You' : clc ? t.advocate.name : `${m.author} (CLC)`} · {when(m.at)}{mine && m.seen ? ' · Seen' : ''}</small>
              {m.case_ref && <a className="tc-ref" href={href}>Matter {m.case_ref}</a>}
              {m.body && <p>{m.body}</p>}
              <ChatMedia attachments={attachments} id={m.id} />
            </div>
          )
        })}
        <div ref={end} />
      </div>

      {error && <p className="fb-error inb-err"><CircleAlert size={16} /> {error}</p>}
      <form className="inb-compose tc-compose" onSubmit={send}>
        <div className="tc-compose-main">
          <ComposerTools file={file} onFile={setFile} onClear={() => setFile(null)}
            onEmoji={(e) => setText((t) => t + e)} progress={progress} />
          {t.matters.length > 0 && (
            <select className="tc-case" value={caseId} onChange={(e) => setCaseId(e.target.value)} aria-label="About a matter (optional)">
              <option value="">About a matter (optional)</option>
              {t.matters.map((m) => <option key={m.id} value={m.id}>{m.reference}</option>)}
            </select>
          )}
          <textarea rows={2} value={text} maxLength={4000} placeholder={clc ? `Write to ${t.advocate.name}…` : 'Write to CLC…'}
            onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) send(e) }} />
        </div>
        <button className="btn btn-gold" disabled={busy || (!text.trim() && !file)} aria-label="Send">{busy ? <Loader2 size={16} className="spin" /> : <Send size={16} />}</button>
      </form>
    </>
  )
}
