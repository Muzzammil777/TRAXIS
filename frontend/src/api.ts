const api = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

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
  if (body) headers['Content-Type'] = 'application/json'
  const response = await fetch(`${api}/api/${path}`, {
    method, headers, cache: 'no-store', signal,
    body: body ? JSON.stringify(body) : undefined,
  })
  if (response.status === 401) throw new Error('Enter a valid access token for this screen.')
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    if (typeof data.detail === 'string') throw new Error(data.detail)
    if (response.status === 422) throw new Error('Check the required fields and their formats.')
    throw new Error('The TRAXIS API could not load this request. Try again.')
  }
  return response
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
