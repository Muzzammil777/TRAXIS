import { Feedback, Skeleton } from './feedback'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { captureTime, labels, localDateTime, readJson } from './api'
import type { Sighting } from './api'
import { TrafficEstimates } from './parking'
import { TrafficInsights } from './trafficInsights'
import { PageHeading } from './pageHeading'

type Counts = { passages: number; distinct_readable: number; unreadable: number; uncertain: number }
type Health = { needs_recording_time?: boolean; id: number; name: string; source_type: string; status: string; frame_at: string | null }
type CameraTotal = Counts & { id: number | null; name: string }
type TrafficReport = {
  totals: Counts
  cameras: CameraTotal[]
  hourly: { hour: string; passages: number }[]
  camera_health: Health[]
}
const counts: [keyof Counts, string, string][] = [
  ['passages', 'Passages', 'Each saved passage. A vehicle can pass more than once.'],
  ['distinct_readable', 'Distinct readable plates', 'Each readable plate is counted once in the selected period.'],
  ['unreadable', 'Unreadable passages', 'A vehicle was detected without usable plate text.'],
  ['uncertain', 'Uncertain reads', 'The plate text needs review. These reads still count as passages.'],
]
const sources = { live: 'Live only', replay: 'Replay only', all: 'Live and replay' }
type Source = keyof typeof sources
const healthLabels: Record<string, string> = {
  stale: 'Downtime · stale feed', unavailable: 'Downtime · source unavailable',
  waiting: 'Downtime · waiting for laptop', stopped: 'Stopped',
  running: 'Running', tested: 'Test frame received', connecting: 'Connecting', ended: 'Replay ended',
}

function recentWindow(hours: number, mode: Source = 'live') {
  const end = new Date()
  const start = new Date(end.getTime() - hours * 3_600_000)
  return { start: localDateTime(start.toISOString()), end: localDateTime(end.toISOString()), mode }
}

function windowParams(filter: ReturnType<typeof recentWindow>) {
  return new URLSearchParams({
    start: new Date(filter.start).toISOString(), end: new Date(filter.end).toISOString(), mode: filter.mode,
  })
}

function exportTotals(report: TrafficReport, window: ReturnType<typeof recentWindow>) {
  const mode = window.mode
  const from = new Date(window.start).toISOString()
  const to = new Date(window.end).toISOString()
  const values = (row: Counts) => counts.map(([key]) => row[key])
  const lines = [
    ['source', 'from_utc', 'to_utc', 'group', 'camera', ...counts.map(([key]) => key)],
    [mode, from, to, 'total', '', ...values(report.totals)],
    ...report.cameras.map(row => [mode, from, to, 'camera', row.name, ...values(row)]),
    ...report.hourly.map(row => [mode,
      new Date(Math.max(Date.parse(from), Date.parse(row.hour))).toISOString(),
      new Date(Math.min(Date.parse(to), Date.parse(row.hour) + 3600000)).toISOString(),
      'hour', '', row.passages, '', '', '']),
  ]
  const cell = (value: number | string) => {
    const text = String(value).replace(/[\r\n\t]/g, ' ')
    return '"' + (/^\s*[=+@-]/.test(text) ? "'" : '') + text.replaceAll('"', '""') + '"'
  }
  const csv = lines.map(row => row.map(cell).join(',')).join('\r\n')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  link.download = 'traxis-traffic-' + from.slice(0, 10) + '.csv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

function Comparison({ filter, token, totals }: {
  filter: ReturnType<typeof recentWindow>; token: string; totals: Counts
}) {
  const [previous, setPrevious] = useState<Counts>()
  const [failure, setFailure] = useState('')
  const [attempt, setAttempt] = useState(0)
  const to = Date.parse(filter.start)
  const from = to - (Date.parse(filter.end) - to)
  useEffect(() => {
    if (!attempt) return
    const controller = new AbortController()
    const params = new URLSearchParams({
      start: new Date(from).toISOString(), end: new Date(to).toISOString(), mode: filter.mode,
    })
    setFailure('')
    readJson<TrafficReport>(`traffic?${params}`, token, controller.signal)
      .then(row => { if (!controller.signal.aborted) setPrevious(row.totals) })
      .catch(err => { if (!controller.signal.aborted) setFailure(err.message) })
    return () => controller.abort()
  }, [attempt, from, to, filter.mode, token])
  if (failure) return <Feedback retry={() => setAttempt(n => n + 1)}>{failure}</Feedback>
  if (!attempt) return <button onClick={() => setAttempt(1)}>Compare previous period</button>
  return previous ? <div className="traffic-compare" role="status">
    <p>Previous period · {new Date(from).toLocaleString()} – {new Date(to).toLocaleString()}</p>
    <dl className="traffic-totals">{counts.map(([key, label]) => {
      const delta = totals[key] - previous[key]
      return <div key={key}><dt>Previous {label.toLowerCase()}</dt>
        <dd>{previous[key]} <small>({delta > 0 ? '+' : ''}{delta} change)</small></dd></div>
    })}</dl>
    <button onClick={() => { setPrevious(undefined); setAttempt(0) }}>Hide comparison</button>
  </div> : <p role="status">Loading previous period…</p>
}

function CameraPassages({ camera, query, token, close, open }: {
  camera: CameraTotal; query: string; token: string; close: () => void; open: (id: number) => void
}) {
  const [rows, setRows] = useState<Sighting[] | null>(null)
  const [next, setNext] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const heading = useRef<HTMLHeadingElement>(null)
  async function load(signal?: AbortSignal, before?: number) {
    setBusy(true)
    setError('')
    const params = new URLSearchParams(query)
    if (camera.id === null) params.set('legacy_camera', camera.name)
    else params.set('camera_id', String(camera.id))
    if (before !== undefined) params.set('before', String(before))
    try {
      const page = await readJson<{ items: Sighting[]; next_before: number | null }>(
        `traffic/sightings?${params}`, token, signal)
      if (signal?.aborted) return
      setRows(previous => before === undefined ? page.items : [...previous ?? [], ...page.items])
      setNext(page.next_before)
    } catch (err) {
      if (!signal?.aborted) setError((err as Error).message)
    } finally {
      if (!signal?.aborted) setBusy(false)
    }
  }
  useEffect(() => {
    const controller = new AbortController()
    heading.current?.focus()
    void load(controller.signal)
    return () => controller.abort()
  }, [camera.id, camera.name, query, token])

  return <section className="panel traffic-panel traffic-drill" aria-label="Counted sightings">
    <div className="incident-title"><h2 ref={heading} tabIndex={-1}>{camera.name} sightings</h2>
      <button onClick={close}>Back to camera totals</button></div>
    {error && <Feedback retry={!rows ? () => void load() : undefined}>{error}</Feedback>}
    {busy && !rows && <Skeleton label="sightings" />}
    {rows?.length ? <ul>{rows.map(row => <li key={row.id}>
      <button className="sighting" onClick={() => open(row.id)}>
        <span>Sighting #{row.id}<small>{row.captured_at ? 'LIVE' : 'REPLAY'} · {captureTime(row)}</small></span>
        <strong className={row.read_status === 'uncertain' ? 'timeline-network' : undefined}>
          {row.normalized_plate ?? labels[row.read_status]}
        </strong>
        {row.normalized_plate && <span>{labels[row.read_status]}</span>}
      </button>
    </li>)}</ul> : rows && <p>No passages for this camera in the selected window.</p>}
    {next !== null && <button className="more" disabled={busy} onClick={() => void load(undefined, next)}>Load older sightings</button>}
  </section>
}

export function Traffic({ token, open }: { token: string; open: (id: number) => void }) {
  const [filter, setFilter] = useState(() => recentWindow(24))
  const [applied, setApplied] = useState(filter)
  const [report, setReport] = useState<TrafficReport | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [camera, setCamera] = useState<CameraTotal | null>(null)
  const [showEmptyHours, setShowEmptyHours] = useState(false)
  const selectedBar = useRef<HTMLButtonElement>(null)
  const displayZone = Intl.DateTimeFormat().resolvedOptions().timeZone
  const dateTime = new Intl.DateTimeFormat(undefined, {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  })

  useEffect(() => {
    const controller = new AbortController()
    const params = windowParams(applied)
    readJson<TrafficReport>(`traffic?${params}`, token, controller.signal)
      .then(data => { if (!controller.signal.aborted) setReport(data) })
      .catch(err => { if (!controller.signal.aborted) setError(err.message) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [applied, token])

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!Number.isFinite(Date.parse(filter.start)) || !Number.isFinite(Date.parse(filter.end)) ||
        Date.parse(filter.end) <= Date.parse(filter.start)) {
      setError('Choose a valid end time after the start time.')
      return
    }
    loadWindow(filter)
  }

  function loadWindow(next: typeof filter) {
    setError('')
    setReport(null)
    setCamera(null)
    setLoading(true)
    setApplied({ ...next })
  }

  function chooseRecent(hours: number) {
    const next = recentWindow(hours || 24, filter.mode)
    if (!hours) {
      const midnight = new Date()
      midnight.setHours(0, 0, 0, 0)
      next.start = localDateTime(midnight.toISOString())
    }
    setFilter(next)
    loadWindow(next)
  }

  const visibleHours = report?.hourly.filter(row => showEmptyHours || row.passages > 0) ?? []
  const maximum = Math.max(1, ...(report?.hourly.map(row => row.passages) ?? []))
  const maxCamera = Math.max(1, ...(report?.cameras.map(row => row.passages) ?? []))
  return <>
    <PageHeading title="Traffic analytics" />
    <section className="panel traffic-panel" aria-label="Traffic filters">
      <div className="traffic-filter-heading">
        <h2>Date range and source</h2>
        <div className="heading-actions">
          <button disabled={loading} onClick={() => chooseRecent(0)}>Today</button>
          <button disabled={loading} onClick={() => chooseRecent(168)}>Last 7 days</button>
          <button disabled={loading} onClick={() => chooseRecent(1)}>Last hour</button>
          <button disabled={loading} onClick={() => chooseRecent(24)}>Last 24 hours</button>
        </div>
      </div>
      <form className="camera-actions traffic-filters" onSubmit={apply}>
        <label>From <input type="datetime-local" required step="1" value={filter.start}
          onChange={e => setFilter({ ...filter, start: e.target.value })} /></label>
        <label>To <input type="datetime-local" required step="1" value={filter.end}
          onChange={e => setFilter({ ...filter, end: e.target.value })} /></label>
        <label>Source <select aria-label="Source" value={filter.mode} onChange={e => setFilter({ ...filter, mode: e.target.value as Source })}>
          {Object.entries(sources).map(([mode, label]) => <option key={mode} value={mode}>{label}</option>)}
        </select></label>
        <button className="primary" disabled={loading}>Apply filters</button>
      </form>
      <p>Times use <strong>{displayZone}</strong>. Set a recording start time in Settings to include a replay.</p>
    </section>
    {loading && <Skeleton label="traffic counts" layout="traffic" />}
    {error && <Feedback retry={!report ? () => loadWindow(applied) : undefined}>{error}</Feedback>}
    {report && <>
      <section className="panel traffic-panel" aria-label="Traffic totals">
        <div className="traffic-totals-heading">
          <h2>Passage summary</h2>
          <p className="traffic-period"><strong>{sources[applied.mode]}</strong> · {dateTime.format(new Date(applied.start))}
            {' – '}{dateTime.format(new Date(applied.end))}</p>
        </div>
        <dl className="traffic-totals">{counts.map(([key, label, description]) =>
          <div key={key}><dt>{label}</dt><dd>{report.totals[key]}</dd><dd className="traffic-description">{description}</dd></div>)}</dl>
        {!report.totals.passages && <p>No passages in the selected window.</p>}
        {applied.mode !== 'live' && report.camera_health.some(camera => camera.needs_recording_time) &&
          <p>Replays without a recording time are excluded. Check Camera availability below.</p>}
        <div className="heading-actions">
          <button onClick={() => exportTotals(report, applied)}>Download totals CSV</button>
          <Comparison filter={applied} token={token} totals={report.totals} />
        </div>
      </section>
      <div className="traffic-layout">
        <section className="panel traffic-panel" aria-label="Passages per camera">
          <h2>Passages per camera</h2>
          <p>Select a camera to inspect the sightings counted in this period.</p>
          {report.cameras.length === 0 ? <p>No camera passages in this window.</p> :
            <ul className="camera-bars">{report.cameras.map(row => <li key={row.id ?? row.name}>
              <button aria-pressed={camera?.id === row.id && camera?.name === row.name}
                aria-label={`${row.name}, ${row.passages} ${row.passages === 1 ? 'passage' : 'passages'}`}
                onClick={event => { selectedBar.current = event.currentTarget; setCamera(row) }}>
                <span>{row.name}{row.id === null && <small>Unregistered</small>}</span>
                <span className="volume-track" aria-hidden="true"><span style={{ width: `${row.passages / maxCamera * 100}%` }} /></span>
                <strong>{row.passages}</strong>
              </button>
            </li>)}</ul>}
        </section>
        <section className="panel traffic-panel" aria-label="Hourly volume">
          <h2>Hourly volume</h2>
          <p>Select an interval to focus the report. {report.totals.passages > 0 && <>Peak volume · {maximum} in one interval.</>}</p>
          <label className="traffic-empty-hours"><input type="checkbox" checked={showEmptyHours}
            onChange={event => setShowEmptyHours(event.target.checked)} /> Show hours with zero passages</label>
          {visibleHours.length === 0 && <p>No hours with passages in this period.</p>}
          <div className="hourly-volume">{visibleHours.map(row => {
            const hour = Date.parse(row.hour)
            const start = new Date(Math.max(hour, Date.parse(applied.start)))
            const end = new Date(Math.min(hour + 3_600_000, Date.parse(applied.end)))
            return <button key={row.hour} className="volume-row" onClick={() => {
              const next = { mode: applied.mode, start: localDateTime(start.toISOString()), end: localDateTime(end.toISOString()) }
              setFilter(next)
              loadWindow(next)
            }}>
              <time dateTime={start.toISOString()}>{dateTime.formatRange(start, end)}</time>
              <span className="volume-track" aria-hidden="true"><span style={{ width: `${row.passages / maximum * 100}%` }} /></span>
              <strong>{row.passages}</strong>
            </button>
          })}</div>
        </section>
      </div>
      {camera && <CameraPassages key={camera.id ?? camera.name} camera={camera}
        query={windowParams(applied).toString()} token={token} close={() => {
          setCamera(null)
          selectedBar.current?.focus()
        }} open={open} />}
      <TrafficEstimates key={`estimates-${windowParams(applied)}`} query={windowParams(applied).toString()} token={token} />
      <TrafficInsights key={`insights-${windowParams(applied)}`} query={windowParams(applied).toString()} token={token} />
      <section className="panel traffic-panel" aria-label="Camera availability">
        <h2>Camera availability</h2>
        <p>Feed status at refresh. Open Traffic patterns and coverage for recorded availability. A zero count means no stored passages.</p>
        {report.camera_health.length ? <ul className="availability-list">{report.camera_health.map(row =>
          <li key={row.id}><strong>{row.name}</strong> <small>{row.source_type === 'replay' ? 'REPLAY' : 'LIVE'}</small>
            <span>{healthLabels[row.status] ?? 'Unavailable'}{row.needs_recording_time && ' · Set recording time'}</span>
            <span>{row.frame_at ? `Last frame ${new Date(row.frame_at).toLocaleString()}` : 'No frame received'}</span>
          </li>)}</ul> : <p>No cameras configured.</p>}
      </section>
    </>}
  </>
}
