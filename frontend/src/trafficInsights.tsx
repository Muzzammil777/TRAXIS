import { lazy, Suspense, useEffect, useState } from 'react'
import { Feedback, Skeleton } from './feedback'
import { readJson } from './api'

const TrafficHeatmap = lazy(() => import('./trafficHeatmap'))

type Insight = {
  categories: { category: string; passages: number }[]
  locations: { camera: string; location: string | null; latitude: number | null; longitude: number | null; passages: number }[]
  availability: { id: number; name: string; running: number; interrupted: number; stopped: number; unknown: number;
    entered: number | null; exited: number | null }[]
  transitions: { origin: string; destination: string; pairs: number; median_seconds: number; p90_seconds: number;
    previous_median_seconds?: number | null; possible_delay?: boolean }[]
}

function interval(seconds: number) {
  const value = Math.round(seconds)
  return `${Math.floor(value / 60)}m ${value % 60}s`
}

export function TrafficInsights({ query, token }: { query: string; token: string }) {
  const [showMap, setShowMap] = useState(false)
  const [open, setOpen] = useState(false)
  const [report, setReport] = useState<Insight>()
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    readJson<Insight>(`traffic/analytics?${query}`, token, controller.signal)
      .then(value => { if (!controller.signal.aborted) setReport(value) })
      .catch(failure => { if (!controller.signal.aborted) setError(failure.message) })
    return () => controller.abort()
  }, [open, query, token, retry])

  return <details className="panel traffic-panel" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Traffic patterns and coverage</summary>
    {error && <Feedback retry={() => { setError(''); setRetry(n => n + 1) }}>{error}</Feedback>}
    {open && !report && !error && <Skeleton label="traffic patterns" />}
    {open && report && <>
      <h3>Passage volume by recorded location</h3>
      {report.locations.some(row => row.latitude !== null && row.longitude !== null) &&
        <button onClick={() => setShowMap(current => !current)}>{showMap ? 'Hide heatmap' : 'Show geographic heatmap'}</button>}
      {showMap && <Suspense fallback={<Skeleton label="traffic heatmap" />}>
        <TrafficHeatmap locations={report.locations} />
      </Suspense>}
      {report.locations.length ? <ul className="traffic-location-bars">
        {report.locations.map((place, index) => <li key={index}>
          <span>{place.location ?? place.camera} · {place.camera}</span>
          <meter aria-label={`Passages at ${place.camera}`} min="0" max={report.locations[0].passages}
            value={place.passages} /><strong>{place.passages}</strong>
        </li>)}
      </ul> : <p>No passage locations in this window.</p>}
      <h3>Vehicle categories</h3>
      {report.categories.length ? <dl className="traffic-totals">{report.categories.map(row => <div key={row.category}>
        <dt>{row.category}</dt><dd>{row.passages}</dd>
      </div>)}</dl> : <p>No classified passages.</p>}
      <h3>Live camera availability and directional crossings</h3>
      {report.availability.length ? <ul className="case-activity">{report.availability.map(row => <li key={row.id}>
        <strong>{row.name}</strong>
        <p>{row.running} running, {row.interrupted} interrupted, {row.stopped} stopped and {row.unknown} unknown 10-second intervals.</p>
        {row.entered === null ? <p>No continuous crossing samples.</p>
          : <p>{row.entered} in · {row.exited} out while comparable counter samples were available.</p>}
      </li>)}</ul> : <p>No live camera history in this scope.</p>}
      <h3>Travel intervals between connected cameras</h3>
      <p>Paired readable plates within one hour. Counts include only links with at least three distinct matched plates.</p>
      {report.transitions.length ? <ul className="case-activity">{report.transitions.map(row => <li key={`${row.origin}:${row.destination}`}>
        <strong>{row.origin} → {row.destination}</strong>
        <p>{row.pairs} observations paired · Median {interval(row.median_seconds)} · 90th percentile {interval(row.p90_seconds)}</p>
        {row.possible_delay && row.previous_median_seconds != null && <p className="read-state uncertain">
          Possible delay compared with the corresponding prior week · Median {interval(row.previous_median_seconds)}.
        </p>}
      </li>)}</ul> : <p>No camera links meeting the minimum sample size.</p>}
    </>}
  </details>
}
