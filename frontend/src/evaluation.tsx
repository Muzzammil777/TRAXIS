import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { readJson, request } from './api'
import { Feedback, Skeleton } from './feedback'

type Source = 'synthetic' | 'held-out-replay' | 'physical-cameras'
type Report = { source: Source } & (
  { kind: 'appearance'; positive_queries: number; negative_queries: number; gallery_size: number; top1: number;
    top5: number; top10: number; false_accepts: number; threshold: number; median_embedding_ms: number } |
  { kind: 'ocr'; exact: number; readable: number; missed: number; total: number; false_candidates: number | null } |
  { kind: 'feeds'; cameras: number; seconds: number; processed: number; dropped: number; reconnects: number | null;
    p95_processing_ms: number | null; maximum_reconnect_ms: number | null })
type Evaluation = { id: number; report: Report; registered_at: string }
const sources: Record<Source, string> = {
  synthetic: 'Synthetic fixture', 'held-out-replay': 'Held-out replay', 'physical-cameras': 'Physical cameras',
}
const kinds = { appearance: 'Appearance retrieval', ocr: 'Plate OCR', feeds: 'Camera processing' }

function values(report: Report): [string, string | number][] {
  if (report.kind === 'appearance') return [
    ['Gallery size', report.gallery_size], ['Recall@1', `${report.top1} / ${report.positive_queries}`],
    ['Recall@5', `${report.top5} / ${report.positive_queries}`], ['Recall@10', `${report.top10} / ${report.positive_queries}`],
    ['False accepts', `${report.false_accepts} / ${report.negative_queries} unknown vehicles at ${report.threshold}`],
    ['Median embedding', `${report.median_embedding_ms} ms`],
  ]
  if (report.kind === 'ocr') return [
    ['Exact readable plates', `${report.exact} / ${report.readable}`],
    ['Missed passages', `${report.missed} / ${report.total}`], ['False candidates', report.false_candidates ?? 'Unavailable'],
  ]
  return [
    ['Cameras', report.cameras], ['Run duration', `${report.seconds} s`],
    ['Processed', report.processed], ['Dropped', report.dropped], ['Measured reconnects', report.reconnects ?? 'Unavailable'],
    ['P95 processing', report.p95_processing_ms === null ? 'Unavailable' : `${report.p95_processing_ms} ms`],
    ['Longest reconnect', report.maximum_reconnect_ms === null ? 'Unavailable' : `${report.maximum_reconnect_ms} ms`],
  ]
}

export function EvaluationWorkspace({ admin }: { admin: string }) {
  const [open, setOpen] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [rows, setRows] = useState<Evaluation[]>()
  const [loadError, setLoadError] = useState('')
  const [saveError, setSaveError] = useState('')
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)
  const [filter, setFilter] = useState<Source | ''>('')
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    setLoadError('')
    void readJson<Evaluation[]>('evaluation-reports', admin, controller.signal)
      .then(result => { if (!controller.signal.aborted) setRows(result) })
      .catch(err => { if (!controller.signal.aborted) setLoadError(err.message) })
    return () => controller.abort()
  }, [open, admin, attempt])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const file = new FormData(form).get('summary')
    if (!(file instanceof File)) return
    setSaved(false)
    setSaveError('')
    setSaving(true)
    try {
      if (file.size > 4096) throw new Error('Choose an aggregate JSON file of 4 KB or less.')
      let payload: unknown
      try { payload = JSON.parse(await file.text()) }
      catch { throw new Error('Choose a valid JSON evaluation report.') }
      if (typeof payload !== 'object' || payload === null || Array.isArray(payload))
        throw new Error('Choose a JSON evaluation report object.')
      await request('evaluation-reports', admin, AbortSignal.timeout(8000), payload)
      form.reset()
      setSaved(true)
      setAttempt(current => current + 1)
    } catch (err) { setSaveError((err as Error).message) }
    finally { setSaving(false) }
  }

  const filtered = rows?.filter(({ report }) => !filter || report.source === filter)
  return <details className="panel case-intake" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Performance evaluations</summary>
    {open && <div className="control-form">
      <p>Import aggregate JSON from a completed evaluation. Check the source and sample counts when comparing results.</p>
      <form className="control-form" onSubmit={event => void submit(event)}>
        <label>Aggregate evaluation report<input type="file" name="summary" accept=".json,application/json" required /></label>
        <button disabled={saving}>Import evaluation</button>
        {saved && <Feedback tone="success" dismiss={() => setSaved(false)}>Evaluation registered.</Feedback>}
        {saveError && <Feedback>{saveError}</Feedback>}
      </form>
      <label>Evaluation source<select value={filter} onChange={event => setFilter(event.target.value as Source | '')}>
        <option value="">All sources</option>
        {Object.entries(sources).map(([key, title]) => <option value={key} key={key}>{title}</option>)}
      </select></label>
      {loadError && <Feedback retry={() => setAttempt(current => current + 1)}>{loadError}</Feedback>}
      {!rows && !loadError && <Skeleton label="performance evaluations" />}
      {!!filtered?.length && <ul className="case-activity">{filtered.map(({ id, report, registered_at }) =>
        <li key={id}>
          <h3>{kinds[report.kind]}</h3>
          <p>{sources[report.source]} · {new Date(registered_at).toLocaleString()}</p>
          <dl className="case-summary">{values(report).map(([label, value]) =>
            <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        </li>)}</ul>}
      {filtered?.length === 0 && <p>No evaluations for the selected source.</p>}
    </div>}
  </details>
}
