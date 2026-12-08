import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { request } from './api'

type SourceOption = 'replay' | 'phone' | 'url' | 'alias'
type Connection = { ip: string; port: string; path: string; reference: string }
const empty = { ip: '', port: '', path: '', reference: '' }
type Registration = { name: string; location_id: number; source_type: 'replay' | 'mjpeg'; source_ref: string; sample_hz: number
  start: boolean; recording_started_at: string | null }

const feedback: Record<string, string> = {
  unreachable: 'Cannot reach the phone at this address and port. Check that both devices are on the same Wi-Fi, the stream is running, and the IP and port match the phone app.',
  no_frame: 'The address responded but did not provide a video frame. Copy the MJPEG stream path from the phone app. The app’s landing page does not supply video.',
  unauthorized: 'The phone refused access. Check its authentication and use a laptop source alias for credentials.',
  invalid_source: 'Check the stream URL or the TRAXIS_CAMERA_ alias in laptop/.env.',
  timeout: 'The laptop did not report a result in time. Check that the camera worker is running, then try again.',
}

function sourceReference(source: SourceOption, connection: Connection) {
  if (source !== 'phone') {
    const reference = connection.reference.trim()
    if (!reference) throw new Error('Enter a source before continuing.')
    if (source === 'url') {
      let parsed: URL
      try {
        if (!/^https?:\/\//i.test(reference)) throw new Error()
        parsed = new URL(reference)
      } catch {
        throw new Error('Enter a valid stream URL beginning with http:// or https://, including the phone’s IP address and port.')
      }
      const hasAuthParameter = [...parsed.searchParams.keys()].some(name =>
        /auth|token|key|pass|secret|sign|session|ticket|jwt|cred|user/i.test(name))
      if (parsed.username || parsed.password || hasAuthParameter || /^https?:\/\/[^/]*@/i.test(reference)) {
        throw new Error('Use a laptop source alias for URLs with credentials.')
      }
    }
    return reference
  }
  const address = connection.ip.trim()
  const parts = address.split('.')
  const ipv4 = parts.length === 4 && parts.every(part => /^(0|[1-9]\d{0,2})$/.test(part) && Number(part) <= 255)
  const ipv6 = address.includes(':') && /^[\da-f:]+$/i.test(address)
  const host = ipv6 ? `[${address}]` : address
  try {
    if (!(ipv4 || ipv6)) throw new Error()
    new URL(`http://${host}`)
  } catch {
    throw new Error('Enter a valid phone IP address, such as 192.168.1.42.')
  }
  const port = connection.port.trim()
  if (!/^\d{1,5}$/.test(port) || Number(port) < 1 || Number(port) > 65535) {
    throw new Error('Enter a port from 1 to 65535, as shown by the phone app.')
  }
  const path = connection.path.trim()
  if (!path.startsWith('/') || /[\s?#\\]/.test(path)) {
    throw new Error('Copy the stream path from the phone app, starting with /, such as /video.')
  }
  return `http://${host}:${Number(port)}${path}`
}

export function CameraRegistration({ token, locations, save }: {
  token: string
  locations: { id: number; name: string }[]
  save: (body: Registration) => Promise<void>
}) {
  const [source, setSource] = useState<SourceOption>('replay')
  const [connection, setConnection] = useState<Connection>(empty)
  const [test, setTest] = useState({ message: '', image: '', failed: false })
  const [testing, setTesting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => pending.current?.abort(), [])

  let url = ''
  if (source === 'phone' || source === 'url') {
    try { url = sourceReference(source, connection) } catch { /* Allow incomplete fields while typing. */ }
  }

  function clearTest() {
    pending.current?.abort()
    pending.current = null
    setTesting(false)
    setTest({ message: '', image: '', failed: false })
    setError('')
  }

  function change(field: keyof Connection, value: string) {
    clearTest()
    setConnection(previous => ({ ...previous, [field]: value }))
  }

  async function testConnection() {
    clearTest()
    const controller = new AbortController()
    pending.current = controller
    let timedOut = false
    const timer = setTimeout(() => { timedOut = true; controller.abort() }, 20_000)
    setTesting(true)
    try {
      const response = await request('camera-tests', token, controller.signal, {
        source_ref: sourceReference(source, connection),
      })
      const { id } = await response.json()
      while (!controller.signal.aborted) {
        const status = await request(`camera-tests/${id}`, token, controller.signal)
        const result = await status.json()
        if (pending.current !== controller) return
        if (result.status === 'ok' && result.image) {
          setTest({ message: 'Connection successful. The laptop decoded a frame.',
            image: `data:image/jpeg;base64,${result.image}`, failed: false })
          return
        }
        if (result.status !== 'queued' && result.status !== 'testing') {
          throw new Error(feedback[result.status] || feedback.no_frame)
        }
        await new Promise(resolve => setTimeout(resolve, 450))
      }
      if (timedOut) throw new Error(feedback.timeout)
    } catch (err) {
      if (pending.current === controller && (!controller.signal.aborted || timedOut)) {
        setTest({ message: timedOut ? feedback.timeout : (err as Error).message, image: '', failed: true })
      }
    } finally {
      clearTimeout(timer)
      if (pending.current === controller) {
        pending.current = null
        setTesting(false)
      }
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const element = event.currentTarget
    const form = new FormData(element)
    setSaving(true)
    setError('')
    try {
      const recording = form.get('recording')
      await save({ name: String(form.get('name')), location_id: Number(form.get('location_id')),
        source_type: source === 'replay' ? 'replay' : 'mjpeg', source_ref: sourceReference(source, connection),
        sample_hz: Number(form.get('sample_hz')), start: source === 'phone' || source === 'url',
        recording_started_at: recording ? new Date(String(recording)).toISOString() : null })
      element.reset()
      clearTest()
      setConnection(empty)
      setSource('replay')
    } catch (err) { setError((err as Error).message) }
    finally { setSaving(false) }
  }

  return <form id="register-camera" className="panel control-form" onSubmit={submit}>
    <h2>Add camera</h2>
    <label>Camera name<input name="name" required maxLength={120} /></label>
    <label>Location<select aria-label="Location" name="location_id" defaultValue="" required>
      <option value="" disabled>Select a location</option>
      {locations.map(place => <option key={place.id} value={place.id}>{place.name}</option>)}
    </select></label>
    <label>Source type<select aria-label="Source type" value={source} onChange={event => {
      clearTest()
      setConnection(empty)
      setSource(event.target.value as SourceOption)
    }}>
      <option value="replay">Local video replay</option>
      <option value="phone">Phone camera (IP address)</option>
      <option value="url">Full stream URL</option>
      <option value="alias">Laptop source alias</option>
    </select></label>
    {source === 'phone' ? <>
      <label>Phone IP address<input value={connection.ip} onChange={event => change('ip', event.target.value)}
        placeholder="192.168.1.42" autoComplete="off" required /></label>
      <fieldset className="connection-fields">
        <legend>Connection settings</legend>
        <label>Port<input value={connection.port} onChange={event => change('port', event.target.value)}
          inputMode="numeric" placeholder="8080" required /></label>
        <label>Stream path<input value={connection.path} onChange={event => change('path', event.target.value)}
          aria-describedby="stream-path-hint" placeholder="/video" required /></label>
        <small id="stream-path-hint">Copy the port and stream path from the phone app. They can vary by app.</small>
      </fieldset>
      <p className="connection-hint">Example <code>http://192.168.1.42:8080/video</code></p>
    </> : <label>{source === 'replay' ? 'Video filename' : source === 'url' ? 'Stream URL' : 'Laptop source alias'}
      <input aria-label={source === 'replay' ? 'Video filename' : source === 'url' ? 'Stream URL' : 'Laptop source alias'}
        value={connection.reference} onChange={event => change('reference', event.target.value)}
        placeholder={{ replay: 'first.mp4', url: 'http://192.168.1.42:8080/video', alias: 'PHONE' }[source]}
        autoComplete="off" maxLength={source === 'replay' ? 180 : 512} required />
      {source === 'url' && <small>Use a local stream URL. Use a laptop source alias for any credentials, including access tokens.</small>}
    </label>}
    {source !== 'replay' && <>
      {url && <p className="connection-hint">Stream URL <output aria-label="Resulting stream URL"><code>{url}</code></output></p>}
      <button type="button" disabled={testing || saving} onClick={() => void testConnection()}>
        {testing ? 'Testing connection…' : 'Test connection'}
      </button>
      {test.message && <p className={test.failed ? 'notice' : 'connection-ok'}
        role={test.failed ? 'alert' : 'status'}>{test.message}</p>}
      {test.image && <div className="image-stage vehicle camera-preview"><img src={test.image} alt="Connection test frame" /></div>}
    </>}
    {source === 'replay' && <label>Recording start time (optional)<input type="datetime-local" name="recording" step="1" />
      <small>Use the recording’s actual local start time to compare it with other cameras.</small>
    </label>}
    <label>Samples per second<input name="sample_hz" type="number" min=".2" max="5" step=".1" defaultValue="1" required /></label>
    {error && <p className="notice" role="alert">{error}</p>}
    <button className="primary" disabled={saving || testing || !locations.length}>Save camera</button>
  </form>
}
