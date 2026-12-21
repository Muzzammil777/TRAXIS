import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { captureTime, labels, timecode } from './api'
import type { Sighting } from './api'
import { confidence, EvidenceImage } from './evidence'
import { ReplayExcerpt } from './replayExcerpt'
import type { MapSelection } from './caseMap'

const networkLabels = {
  compatible: 'Compatible with the configured network',
  coverage_unknown: 'Connection unknown with current coverage',
  camera_unregistered: 'Network check unavailable for an unregistered camera',
  same_camera: 'Same camera',
  time_unavailable: 'Network check unavailable without comparable capture times',
}
export type Observation = Sighting & {
  elapsed_seconds: number | null
  network_status?: keyof typeof networkLabels
  capture_order_uncertain?: boolean
  capture_consistency?: { compared_sighting_id: number; kind: 'simultaneous_read' }
}
const CaseMap = lazy(() => import('./caseMap'))

function elapsed(seconds: number) {
  const minutes = Math.floor(seconds / 60)
  const remaining = Math.floor(seconds % 60)
  return minutes > 0 ? `${minutes} min ${remaining} sec` : `${remaining} sec`
}

export function Timeline({ entries, open, token, actions, details, initialSightingId }: {
  entries: Observation[]; open: (id: number) => void; token: string; actions?: (row: Observation) => ReactNode; details: ReactNode
  initialSightingId?: number
}) {
  const [selection, setSelection] = useState<MapSelection | null>(() =>
    initialSightingId !== undefined && entries.some(row => row.id === initialSightingId)
      ? { id: initialSightingId, focus: false } : null)
  const [playing, setPlaying] = useState(false)
  const timeline = useRef<HTMLOListElement>(null)
  const selectPin = useCallback((id: number) => setSelection({ id, focus: false }), [])
  const selected = entries.find(row => row.id === selection?.id)
    ?? entries.filter(row => row.observed_at).at(-1) ?? entries.at(-1)
  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(() => {
      const index = entries.findIndex(row => row.id === selected?.id)
      const next = entries[index + 1]
      if (next) setSelection({ id: next.id, focus: false })
      else setPlaying(false)
    }, 2300)
    return () => clearTimeout(timer)
  }, [entries, playing, selected?.id])
  const mapped = entries.filter(row => row.latitude !== null && row.longitude !== null)
  const overlap = new Set(mapped.map(row => `${row.longitude},${row.latitude}`)).size < mapped.length
  useEffect(() => {
    const list = timeline.current
    const row = list?.querySelector<HTMLLIElement>('li:has(button[aria-pressed="true"])')
    if (!list || !row) return
    if (row.offsetTop < list.scrollTop) list.scrollTop = row.offsetTop
    else if (row.offsetTop + row.offsetHeight > list.scrollTop + list.clientHeight)
      list.scrollTop = row.offsetTop + row.offsetHeight - list.clientHeight
  }, [selected?.id])
  return <section className="case-timeline" aria-label="Confirmed camera sightings">
    <h3>Confirmed camera sightings</h3>
    {entries.some(row => row.capture_consistency) && <p className="read-state uncertain">
      Check camera clocks and plate evidence. This case has nearly simultaneous live reads at separated cameras.
    </p>}
    {entries.length === 0 ? <>
      <p className="empty-timeline">No confirmed observations to map. Confirm a matching incident in Operations.</p>
      {details}
    </> : <>
      <p>The road taken between cameras is unknown. Network checks allow skipped cameras and gaps in coverage.</p>
      <div className="trajectory-panels">
      <div className="trajectory-context">
      <div className="trajectory-observations">
      <section className="trajectory-panel">
        <h4>Camera map</h4>
        <Suspense fallback={<p role="status">Loading the map…</p>}>
          <CaseMap entries={entries} selection={selection?.id === selected?.id ? selection : selected ? { id: selected.id, focus: false } : null}
            select={selectPin} />
        </Suspense>
        {overlap && <p className="timeline-network">Some positions share a marker group. Each numbered pin selects a separate sighting.</p>}
      </section>
      <section className="trajectory-panel">
      <h4>Timeline</h4>
      {entries.length > 1 && <button type="button" onClick={() => {
        if (!playing) setSelection({ id: entries[0].id, focus: false })
        setPlaying(current => !current)
      }}>{playing ? 'Pause sightings' : 'Play sightings'}</button>}
      <ol ref={timeline} onKeyDown={event => {
        if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return
        const index = entries.findIndex(row => row.id === selected?.id)
        const next = Math.min(entries.length - 1, Math.max(0, index + (event.key === 'ArrowDown' ? 1 : -1)))
        event.preventDefault()
        setPlaying(false)
        setSelection({ id: entries[next].id, focus: false })
        timeline.current?.querySelectorAll<HTMLButtonElement>('li > button').item(next)?.focus()
      }}>{entries.map((row, index) => <li key={row.id}>
        {index > 0 && row.elapsed_seconds !== null && <p className="timeline-interval">{elapsed(row.elapsed_seconds)}</p>}
        {row.network_status && <p className="timeline-network">{networkLabels[row.network_status]}</p>}
        {row.capture_order_uncertain && <p className="timeline-network">Capture order uncertain · shared timestamp</p>}
        <button aria-pressed={row.id === selected?.id} onClick={() => { setPlaying(false); setSelection({ id: row.id, focus: !matchMedia("(prefers-reduced-motion: reduce)").matches }) }}>
          <strong>{index + 1}. {row.camera}</strong>
          <span>{row.location ?? 'Camera location unavailable'}</span>
          <span>{row.captured_at ? 'LIVE' : 'REPLAY'} · {captureTime(row)}
            {!row.observed_at && !row.captured_at && ` · Clip ${timecode(row.timestamp_ms)}`}</span>
          {(row.latitude === null || row.longitude === null) && <small>Camera location not mapped</small>}
        </button>
      </li>)}</ol>
      </section>
      </div>
      {details}
      </div>
      {selected && <section className="trajectory-panel case-sighting-evidence" aria-label="Selected sighting evidence">
        <h4>Sighting #{selected.id} · {selected.camera}</h4>
        <p className="selection-caption">{captureTime(selected)} · {selected.captured_at ? 'LIVE' : 'REPLAY'}</p>
        {selected.capture_consistency && <p className="read-state uncertain">
          Compare with sighting #{selected.capture_consistency.compared_sighting_id} and verify both camera clocks.
        </p>}
        <dl>
          <div className="ocr"><dt>Plate read</dt><dd>{selected.raw_ocr || labels[selected.read_status]}</dd>
            {selected.raw_ocr && selected.read_status !== 'readable' && <span className="read-state uncertain">
              {labels[selected.read_status]}
            </span>}
          </div>
          <div><dt>OCR confidence</dt><dd>{confidence(selected.ocr_confidence)}</dd></div>
        </dl>
        <EvidenceImage key={`vehicle-${selected.id}`} id={selected.id} token={token} kind="vehicle" />
        {selected.has_plate_crop
          ? <EvidenceImage key={`plate-${selected.id}`} id={selected.id} token={token} kind="plate" />
          : <p>No plate crop available.</p>}
        <ReplayExcerpt row={selected} key={selected.id} />
        <div className="camera-actions">
          <button onClick={() => open(selected.id)}>Open full evidence</button>
          {actions?.(selected)}
        </div>
      </section>}
      </div>
    </>}
  </section>
}
