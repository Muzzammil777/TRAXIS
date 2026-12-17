import { Feedback } from './feedback'
import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import { timecode } from './api'
import type { Sighting } from './api'

const maxSize = 128 * 1024 * 1024
const secondsOnEachSide = 4

export function ReplayExcerpt({ row }: { row: Sighting }) {
  const video = useRef<HTMLVideoElement>(null)
  const sequence = useRef(0)
  const [fileUrl, setFileUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [bounds, setBounds] = useState<{ start: number; end: number } | null>(null)
  const at = row.timestamp_ms / 1000
  useEffect(() => () => { sequence.current += 1 }, [])
  useEffect(() => () => { if (fileUrl) URL.revokeObjectURL(fileUrl) }, [fileUrl])

  if (row.captured_at || !/^[0-9a-f]{64}$/i.test(row.clip_sha256) || !Number.isFinite(at) || at < 0) return null

  async function choose(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0]
    event.currentTarget.value = ''
    if (!file) return
    const current = ++sequence.current
    setBounds(null)
    setFileUrl('')
    setError('')
    setBusy(true)
    try {
      if (file.size > maxSize) throw new Error('Choose the original recording (128 MiB or smaller).')
      if (!globalThis.crypto?.subtle) throw new Error('Open TRAXIS over HTTPS or localhost to verify the recording.')
      const hash = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
      const digest = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('')
      if (current !== sequence.current) return
      if (digest !== row.clip_sha256.toLowerCase()) throw new Error('This is not the recording used for this sighting.')
      setFileUrl(URL.createObjectURL(file))
    } catch (err) {
      if (current === sequence.current) setError(err instanceof Error ? err.message : 'Could not read the recording.')
    } finally {
      if (current === sequence.current) setBusy(false)
    }
  }

  return <details className="panel control-form">
    <summary>Play replay excerpt</summary>
    <p>The original file stays on this device. Nothing is uploaded.</p>
    <label>Original replay recording<input type="file" accept="video/*,.mp4,.webm,.mov" disabled={busy} onChange={choose} /></label>
    {busy && <p role="status">Checking the recording…</p>}
    {error && <Feedback>{error}</Feedback>}
    {fileUrl && <>
      <video ref={video} src={fileUrl} preload="metadata" muted playsInline
        aria-label="Replay excerpt" className="replay-excerpt"
        onLoadedMetadata={event => {
          const element = event.currentTarget
          if (!Number.isFinite(element.duration) || at >= element.duration) {
            setError('This recording cannot be played at the saved sighting time.')
            return
          }
          const start = Math.max(0, at - secondsOnEachSide)
          const end = Math.min(element.duration, at + secondsOnEachSide)
          setBounds({ start, end })
          element.currentTime = start
        }}
        onError={() => { setBounds(null); setError('This browser could not play the original recording.') }}
        onTimeUpdate={event => {
          if (bounds && event.currentTarget.currentTime >= bounds.end) event.currentTarget.pause()
        }} />
      {bounds && <>
        <p>{timecode(Math.round(bounds.start * 1000))} to {timecode(Math.round(bounds.end * 1000))}</p>
        <div className="camera-actions">
          <button type="button" onClick={() => {
            const player = video.current
            if (!player) return
            player.currentTime = bounds.start
            void player.play().catch(() => setError('Playback could not start. Try again.'))
          }}>Play excerpt</button>
          <button type="button" onClick={() => video.current?.pause()}>Pause excerpt</button>
        </div>
      </>}
    </>}
  </details>
}
