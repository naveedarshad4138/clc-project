// Calls to the Django API with the signed-in user's portal tokens.
// The access token is short-lived (15 min). When the API answers 401 we trade the refresh
// token for a new pair once and retry; if that fails the user is sent back to the login page.

import { navigate } from '../router.js'

export class ApiError extends Error {
  constructor(status, data) {
    super(data?.detail || data?.error || `Request failed (${status})`)
    this.status = status
    this.data = data
  }
}

const KEY = 'clc_auth'

export function readAuth() {
  try {
    return JSON.parse(sessionStorage.getItem(KEY))
  } catch {
    return null
  }
}

export function clearAuth() {
  sessionStorage.removeItem(KEY)
}

let refreshing = null // one refresh at a time, shared by every request that hits a 401

function refreshTokens() {
  if (!refreshing) {
    refreshing = (async () => {
      const auth = readAuth()
      if (!auth?.refresh) return false
      try {
        const res = await fetch('/api/auth/refresh/', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh: auth.refresh }),
        })
        if (!res.ok) return false
        const data = await res.json()
        sessionStorage.setItem(KEY, JSON.stringify({ ...auth, access: data.access, refresh: data.refresh }))
        return true
      } catch {
        return false
      }
    })().finally(() => { refreshing = null })
  }
  return refreshing
}

function sessionExpired() {
  clearAuth()
  navigate('/login')
}

async function send(path, method, body, extra) {
  const access = readAuth()?.access
  return fetch(`/api/${path}`, {
    method,
    // FormData (file uploads) sets its own multipart header
    headers: { ...(body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), ...(access ? { Authorization: `Bearer ${access}` } : {}), ...extra },
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  })
}

export async function api(path, { method = 'GET', body, headers } = {}) {
  let res = await send(path, method, body, headers)
  if (res.status === 401 && readAuth()?.refresh) {
    if (await refreshTokens()) res = await send(path, method, body, headers)
    else sessionExpired()
  }
  if (res.status === 204) return null
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new ApiError(res.status, data)
  return data
}

// File uploads go through XHR so the screen can show real upload progress.
// fetch() cannot report how much of a body has been sent.
function uploadOnce(path, form, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const access = readAuth()?.access
    xhr.open('POST', `/api/${path}`)
    xhr.timeout = 600000 // slow phone networks can take a while for a large video
    if (access) xhr.setRequestHeader('Authorization', `Bearer ${access}`)
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total) }
    xhr.onload = () => {
      let data = {}
      try { data = xhr.responseText ? JSON.parse(xhr.responseText) : {} } catch { data = {} }
      resolve({ status: xhr.status, data })
    }
    xhr.onerror = () => reject(new ApiError(0, { detail: 'Could not reach the server. Check your connection and try again.' }))
    xhr.ontimeout = () => reject(new ApiError(0, { detail: 'The upload timed out. Please try again.' }))
    xhr.send(form)
  })
}

export async function upload(path, form, onProgress) {
  onProgress?.(0)
  let res = await uploadOnce(path, form, onProgress)
  if (res.status === 401 && readAuth()?.refresh) {
    if (await refreshTokens()) res = await uploadOnce(path, form, onProgress)
    else sessionExpired()
  }
  if (res.status === 204) return null
  if (res.status < 200 || res.status >= 300) throw new ApiError(res.status, res.data)
  onProgress?.(1) // the file is in; the server is still saving and answering
  return res.data
}

// Downloads a protected file (the browser cannot send our token on a plain link).
export async function download(path, filename) {
  let res = await send(path, 'GET')
  if (res.status === 401 && (await refreshTokens())) res = await send(path, 'GET')
  if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => ({})))
  const url = URL.createObjectURL(await res.blob())
  const a = Object.assign(document.createElement('a'), { href: url, download: filename })
  a.click()
  URL.revokeObjectURL(url)
}

// Ends the portal session on the server and revokes the refresh token, then clears the browser.
export async function signOut() {
  const auth = readAuth()
  try {
    if (auth?.access) await api('auth/logout/', { method: 'POST', body: { refresh: auth.refresh } })
  } catch { /* offline or already expired: still sign out locally */ }
  clearAuth()
  navigate('/login')
}
