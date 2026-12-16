import { useEffect, useState } from 'react'
import { Check, CircleAlert, DatabaseBackup, Download, Loader2, TriangleAlert } from 'lucide-react'
import { api, download } from './api.js'
import { Badge, Card, Field, PageHead } from './shared.jsx'

/* Super admin > Settings: the daily database backup. All times are Tanzania time, whatever the browser's clock. */

const eat = (d) => new Date(d).toLocaleString('en-GB', { timeZone: 'Africa/Dar_es_Salaam', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
const size = (n) => (n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(1)} MB`)

const CHANGED = 'clc-backup-changed' // tells the warning to look again at once

/* The warning shown on every super admin page when a backup was missed or failed. */
export function BackupAlert() {
  const [text, setText] = useState('')
  useEffect(() => {
    const load = () => api('admin/backups/').then((r) => setText(r.alert || '')).catch(() => {})
    load()
    const t = setInterval(load, 60000)
    window.addEventListener(CHANGED, load)
    return () => { clearInterval(t); window.removeEventListener(CHANGED, load) }
  }, [])
  if (!text) return null
  return <div className="d-backup-alert" role="alert"><TriangleAlert size={20} /><span>{text}</span><a href="/app/admin/settings">Backup settings</a></div>
}

export default function AdminSettings() {
  const [s, setS] = useState(null)
  const [f, setF] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const [running, setRunning] = useState(false)
  const [done, setDone] = useState(false)

  const apply = (data) => { setS(data); setF({ enabled: data.enabled, time: data.time }) }
  useEffect(() => {
    api('admin/backups/').then(apply).catch((e) => setError(e.message))
    const t = setInterval(() => api('admin/backups/').then(setS).catch(() => {}), 60000) // refreshes the history, not the form
    return () => clearInterval(t)
  }, [])

  const set = (k, v) => { setSaved(false); setF({ ...f, [k]: v }) }
  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      apply(await api('admin/backups/', { method: 'PATCH', body: f }))
      setSaved(true)
      window.dispatchEvent(new Event(CHANGED))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  const backUpNow = async () => {
    setRunning(true)
    setDone(false)
    setError('')
    try {
      const data = await api('admin/backups/', { method: 'POST' })
      setS(data)
      if (data.runs[0]?.ok) setDone(true)
      else setError('The backup failed. The reason is in the history below.')
      window.dispatchEvent(new Event(CHANGED))
    } catch (e) {
      setError(e.message)
    } finally {
      setRunning(false)
    }
  }
  const get = (r) => { setError(''); download(`admin/backups/${r.id}/download/`, r.filename).catch((e) => setError(e.message)) }

  if (!s) return <><PageHead title="Settings" /><div className="fb-center-inline">{error ? <p className="fb-error"><CircleAlert size={18} /> {error}</p> : <Loader2 className="spin" />}</div></>

  return (
    <>
      <PageHead title="Settings" sub={`The database is backed up to the server's disk once a day. Only the last ${s.keep_days} days are kept; older files are deleted automatically.`} />

      <Card title="Automatic database backup">
        <form className="d-form" onSubmit={save}>
          <label className="d-check"><input type="checkbox" checked={f.enabled} onChange={(e) => set('enabled', e.target.checked)} /> Back up automatically every day</label>
          <Field label="Time (Tanzania time)"><input type="time" required value={f.time} onChange={(e) => set('time', e.target.value)} /></Field>
          <p className="d-hint">{s.next_run ? `Next backup: ${eat(s.next_run)}.` : 'Automatic backup is off. No new backups are being made.'}</p>
          <div className="lv-actions">
            {saved && <span className="lv-saved"><Check size={16} /> Saved</span>}
            <button className="btn btn-gold" disabled={busy}>{busy ? <Loader2 size={16} className="spin" /> : 'Save changes'}</button>
          </div>
        </form>
      </Card>

      <Card title="Database backup history" action={
        <button className="btn btn-gold" onClick={backUpNow} disabled={running}>
          {running ? <><Loader2 size={16} className="spin" /> Backing up…</> : <><DatabaseBackup size={16} /> Back up now</>}
        </button>}>
        <p className="d-hint">A new backup replaces an earlier one made on the same day.</p>
        {done && <p className="lv-saved" role="status"><Check size={16} /> Backup made</p>}
        {error && <p className="fb-error" role="alert"><CircleAlert size={16} /> {error}</p>}
        {s.runs.length === 0 ? <p className="fb-muted">No backups yet.</p> : (
          <div className="d-table-wrap">
            <table className="d-table">
              <thead><tr><th>Date and time (Tanzania)</th><th>Result</th><th>Size</th><th>Dump file</th></tr></thead>
              <tbody>
                {s.runs.map((r) => (
                  <tr key={r.id}>
                    <td className="nowrap">{eat(r.at)}</td>
                    <td><Badge tone={r.ok ? 'green' : 'red'}>{r.ok ? 'Success' : 'Failed'}</Badge>{!r.ok && <small className="d-backup-error">{r.error}</small>}</td>
                    <td className="nowrap">{r.ok ? size(r.size) : '—'}</td>
                    <td>{r.available
                      ? <button className="btn btn-gold" onClick={() => get(r)} aria-label={`Download the backup of ${eat(r.at)}`}><Download size={15} /> Download</button>
                      : <span className="fb-muted">{r.ok ? 'Deleted (no longer kept)' : '—'}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}
