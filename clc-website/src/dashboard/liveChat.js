import { useEffect, useRef, useState } from 'react'
import { readAuth } from './api.js'

/* One WebSocket per browser tab, shared by everything in the portal that wants live chat updates (the chat pages, the sidebar badge, the bell).
   The server only says "something changed"; each listener then reloads what it shows over the normal API, so no message text travels on it.
   While the socket is down the listeners poll faster, so nothing stops working. */
const listeners = new Set()
const statuses = new Set()
let ws = null
let timer = null
let tries = 0
let live = false

const setLive = (v) => { live = v; statuses.forEach((f) => f(v)) }

function open() {
  timer = null
  const token = readAuth()?.access // the page's own requests keep this fresh, so a retry after an expiry works
  if (!token || listeners.size === 0) return
  const sock = new WebSocket(`${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}/ws/team-chat/?token=${encodeURIComponent(token)}`)
  ws = sock
  sock.onopen = () => { tries = 0; setLive(true); listeners.forEach((f) => f(null)) } // catch up on anything missed while it was down
  sock.onmessage = (e) => {
    let m = null
    try { m = JSON.parse(e.data) } catch { /* unreadable: just reload everything */ }
    listeners.forEach((f) => f(m))
  }
  sock.onclose = () => {
    if (ws !== sock) return // replaced, or closed on purpose
    ws = null
    setLive(false)
    if (listeners.size) timer = setTimeout(open, Math.min(30000, 1000 * 2 ** tries++))
  }
}

/* Calls onChange(message | null) whenever the server reports a change (null = reconnected, reload everything).
   Returns true while the socket is up. Pass enabled=false for roles that have no live chat. */
export function useLiveChat(onChange, enabled = true) {
  const [isLive, setIsLive] = useState(live)
  const cb = useRef(onChange)
  useEffect(() => { cb.current = onChange })
  useEffect(() => {
    if (!enabled) return undefined
    const on = (m) => cb.current(m)
    listeners.add(on)
    statuses.add(setIsLive)
    setIsLive(live)
    if (!ws && !timer) open()
    return () => {
      listeners.delete(on)
      statuses.delete(setIsLive)
      if (listeners.size === 0) {
        clearTimeout(timer)
        timer = null
        const s = ws
        ws = null
        s?.close()
        live = false
      }
    }
  }, [enabled])
  return enabled && isLive
}
