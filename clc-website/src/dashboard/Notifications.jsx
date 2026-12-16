import { useCallback, useEffect, useRef, useState } from 'react'
import { Bell as BellIcon, CheckCheck } from 'lucide-react'
import { api } from './api.js'
import { useLiveChat } from './liveChat.js'

const CHAT_ROLES = ['admin', 'advocate'] // the roles that have the private team chat

/* How many team chat messages are still unread: the badge next to "Team chat" in the sidebar. */
export function useChatUnread(role) {
  const has = CHAT_ROLES.includes(role)
  const [n, setN] = useState(0)
  const load = useCallback(() => { if (has) api(`${role}/team-chat/unread/`).then((r) => setN(r.unread)).catch(() => {}) }, [role, has])
  const live = useLiveChat(load, has)
  useEffect(() => {
    load()
    const t = setInterval(load, live ? 60000 : 15000)
    return () => clearInterval(t)
  }, [load, live])
  return has ? n : 0
}

const ago = (d) => {
  const m = Math.round((Date.now() - new Date(d)) / 60000)
  if (m < 1) return 'now'
  if (m < 60) return `${m} min`
  if (m < 1440) return `${Math.round(m / 60)} h`
  return new Date(d).toLocaleDateString([], { day: 'numeric', month: 'short' })
}

// Where a notification takes the person, for the role they are working as
const linkFor = (role, n) => {
  const id = n.entity_id
  if (n.entity_type === 'case' && id) return role === 'admin' ? `/app/admin/matters/${id}` : role === 'advocate' ? `/app/advocate/matters/${id}` : null
  if (n.entity_type === 'case_message' && id) return role === 'admin' ? `/app/admin/matters/${id}` : role === 'advocate' ? `/app/advocate/matters/${id}` : null
  if (n.entity_type === 'conversation' && id && role === 'admin') return `/app/admin/conversations/${id}`
  if (n.entity_type === 'team_chat') return CHAT_ROLES.includes(role) ? `/app/${role}/team-chat` : null
  if (n.entity_type === 'appointment') return role === 'admin' ? '/app/admin/appointments' : role === 'advocate' ? '/app/advocate' : null
  if (n.entity_type === 'firm_application' && role === 'admin') return '/app/admin/firms'
  return null
}

/* The bell in the top bar: the in-app notifications of the role the person is working as. */
export function Bell({ role }) {
  const [open, setOpen] = useState(false)
  const [data, setData] = useState({ unread: 0, items: [] })
  const ref = useRef(null)

  const load = useCallback(() => api('notifications/').then(setData).catch(() => {}), [])
  useLiveChat(load, CHAT_ROLES.includes(role)) // a team chat message adds a bell entry at once
  useEffect(() => {
    load()
    const t = setInterval(load, 30000) // other alerts (a matter assigned, a client waiting...) have no live push, so look now and then
    return () => clearInterval(t)
  }, [load])

  useEffect(() => {
    const close = (e) => { if (e.type === 'keydown' ? e.key === 'Escape' : ref.current && !ref.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', close)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', close) }
  }, [])

  const read = (id) => api('notifications/read/', { method: 'POST', body: id ? { id } : {} }).then(load).catch(() => {})
  const unread = data.unread

  return (
    <div className="d-bellwrap" ref={ref}>
      <button className="d-icon-btn d-bell" aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'} aria-haspopup="menu" aria-expanded={open}
        onClick={() => { setOpen((o) => !o); load() }}>
        <BellIcon size={19} />{unread > 0 && <b>{unread > 9 ? '9+' : unread}</b>}
      </button>
      {open && (
        <div className="d-bell-menu" role="menu">
          <div className="d-bell-head">
            <strong>Notifications</strong>
            {unread > 0 && <button onClick={() => read()}><CheckCheck size={14} /> Mark all read</button>}
          </div>
          {data.items.length === 0 && <p className="d-bell-empty">No notifications yet.</p>}
          {data.items.map((n) => {
            const href = linkFor(role, n)
            const body = (
              <>
                <span className="d-bell-dot" />
                <span><strong>{n.subject}</strong>{n.body && <small>{n.body}</small>}</span>
                <em>{ago(n.at)}</em>
              </>
            )
            const click = () => { if (!n.read) read(n.id); setOpen(false) }
            return href
              ? <a key={n.id} href={href} role="menuitem" className={`d-bell-item ${n.read ? '' : 'new'}`} onClick={click}>{body}</a>
              : <button key={n.id} role="menuitem" className={`d-bell-item ${n.read ? '' : 'new'}`} onClick={click}>{body}</button>
          })}
        </div>
      )}
    </div>
  )
}
