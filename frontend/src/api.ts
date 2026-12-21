const api = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

export async function readiness(signal: AbortSignal) {
  const response = await fetch(`${api}/api/ready`, { cache: 'no-store', signal })
  const data = await response.json()
  if (!data.build || !data.status) throw new Error('Unknown release')
  return data as { build: string; status: string }
}

export type Sighting = {
  id: number
  camera: string
  camera_id: number | null
  location: string | null
  captured_at: string | null
  observed_at: string | null
  latitude: number | null
  longitude: number | null
  review_statuses?: ReviewStatus[]
  clip_sha256: string
  passage_start_ms: number
  timestamp_ms: number
  frame_count: number
  raw_ocr: string | null
  normalized_plate: string | null
  read_status: 'readable' | 'uncertain' | 'unreadable'
  vehicle_confidence: number | null
  plate_confidence: number | null
  ocr_confidence: number | null
  has_plate_crop: boolean
}

export type ReviewStatus = 'pending' | 'confirmed' | 'dismissed'
export const reviewLabels: Record<ReviewStatus, string> = {
  pending: 'Pending review', confirmed: 'Confirmed', dismissed: 'Dismissed',
}

export const labels = { readable: 'OCR read', uncertain: 'Uncertain read', unreadable: 'Unreadable' } as const

export async function request(path: string, token: string, signal?: AbortSignal, body?: object, method = body ? 'POST' : 'GET') {
  const headers: Record<string, string> = {}
  if (token) headers.Authorization = `Bearer ${token}`
  const multipart = body instanceof FormData
  if (body && !multipart) headers['Content-Type'] = 'application/json'
  const response = await fetch(`${api}/api/${path}`, {
    method, headers, cache: 'no-store', signal,
    body: multipart ? body : body ? JSON.stringify(body) : undefined,
  })
  if (response.status === 401) {
    if (token.startsWith('trs_')) {
      window.dispatchEvent(new CustomEvent('traxis:session-expired', { detail: token }))
      throw new Error('Your staff session expired. Sign in again.')
    }
    throw new Error(path === 'staff/login' ? 'Invalid staff sign-in.' : 'Enter a valid access token for this screen.')
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    if (typeof data.detail === 'string') throw new Error(data.detail)
    if (response.status === 422) throw new Error('Check the required fields and their formats.')
    throw new Error('The TRAXIS API could not load this request. Try again.')
  }
  return response
}

// Bound a polling read through body consumption, not just response headers.
export async function readWithDeadline<T>(
  path: string, token: string, signal: AbortSignal, read: (response: Response) => Promise<T>,
  timeoutMs = 8000,
): Promise<T> {
  signal.throwIfAborted()
  const controller = new AbortController()
  let timedOut = false
  const cancel = () => controller.abort(signal.reason)
  signal.addEventListener('abort', cancel, { once: true })
  const timer = setTimeout(() => { timedOut = true; controller.abort() }, timeoutMs)
  try {
    const result = await read(await request(path, token, controller.signal))
    controller.signal.throwIfAborted()
    return result
  } catch (err) {
    signal.throwIfAborted()
    if (timedOut) throw new Error('The TRAXIS API request timed out.')
    throw err
  } finally {
    clearTimeout(timer)
    signal.removeEventListener('abort', cancel)
  }
}

export function timecode(ms: number) {
  const seconds = Math.floor(ms / 1000)
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map(part => String(part).padStart(2, '0')).join(':') + '.' + String(ms % 1000).padStart(3, '0')
}

export function sightingTime(row: Sighting) {
  const observed = row.observed_at ?? row.captured_at
  return observed ? new Date(observed).toLocaleString() : timecode(row.timestamp_ms)
}

export function captureTime(row: Sighting) {
  return row.observed_at || row.captured_at ? sightingTime(row) : 'Recording time unavailable'
}

export function localDateTime(value: string | null | undefined) {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 19)
}

// Use the same bounded read as polling for user-initiated loads, including the body.
export function readJson<T>(path: string, token: string, signal = new AbortController().signal) {
  return readWithDeadline<T>(path, token, signal, response => response.json())
}
