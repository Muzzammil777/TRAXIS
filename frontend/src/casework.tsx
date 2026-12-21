import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { readJson, request } from './api'
import { Feedback, Skeleton } from './feedback'
import type { Observation } from './trajectory'

function useOptionalData<T>(path: string, token: string, open: boolean) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    readJson<T>(path, token, controller.signal).then(value => {
      if (!controller.signal.aborted) { setData(value); setError('') }
    }).catch(failure => { if (!controller.signal.aborted) setError(failure.message) })
    return () => controller.abort()
  }, [path, token, open, revision])
  return { data, error, setError, refresh: () => setRevision(n => n + 1) }
}

type DiaryEntry = {
  event_id: number; kind: string; occurred_at: string; actor: string | null; detail: string; sighting_id: number | null
}

export function CaseDiary({ id, token, closed, sightings, openSighting }: {
  id: number; token: string; closed: boolean; sightings: Observation[]; openSighting: (id: number) => void
}) {
  const [open, setOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const { data, error, setError, refresh } = useOptionalData<DiaryEntry[]>(`cases/${id}/activity`, token, open)

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = new FormData(form)
    setSaving(true)
    setError('')
    try {
      await request(`cases/${id}/notes`, token, undefined, {
        note: fields.get('note'), sighting_id: Number(fields.get('sighting')) || null,
      })
      form.reset()
      refresh()
    } catch (failure) { setError((failure as Error).message) }
    finally { setSaving(false) }
  }

  return <details className="panel control-form" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Case diary and evidence bookmarks</summary>
    {error && <Feedback retry={refresh}>{error}</Feedback>}
    {open && !data && !error && <Skeleton label="case activity" />}
    {data && <ul className="case-activity">{[...data].reverse().map(entry => <li key={`${entry.kind}-${entry.event_id}`}>
      <small>{new Date(entry.occurred_at).toLocaleString()} · {entry.kind}{entry.actor ? ` · ${entry.actor}` : ''}</small>
      <p>{entry.detail}</p>
      {entry.sighting_id !== null &&
        <button type="button" onClick={() => openSighting(entry.sighting_id!)}>Open evidence #{entry.sighting_id}</button>}
    </li>)}</ul>}
    {open && !closed && <form className="control-form" onSubmit={event => void save(event)}>
      <label>Case note<textarea name="note" maxLength={300} required /></label>
      {sightings.length > 0 && <label>Bookmark evidence<select name="sighting">
        <option value="">No evidence bookmark</option>
        {sightings.map(row => <option key={row.id} value={row.id}>#{row.id} · {row.camera}</option>)}
      </select></label>}
      <button disabled={saving}>Save case note</button>
    </form>}
  </details>
}

type Handover = {
  sla_minutes: number
  cases: { case_id: number; reported_at: string; pending: number; overdue: number }[]
  notes: { id: number; note: string; actor: string; recorded_at: string }[]
}
export function ShiftHandover({ token, openCase }: { token: string; openCase: (id: number) => void }) {
  const [open, setOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const { data, error, setError, refresh } = useOptionalData<Handover>('shift-handover', token, open)

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = new FormData(form)
    setSaving(true)
    try {
      await request('shift-handover', token, undefined, { note: fields.get('note') })
      form.reset()
      refresh()
    } catch (failure) { setError((failure as Error).message) }
    finally { setSaving(false) }
  }

  return <details className="panel control-form" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Shift handover</summary>
    {open && <>
      <button type="button" onClick={refresh}>Refresh briefing</button>
      {error && <Feedback retry={refresh}>{error}</Feedback>}
      {!data && !error && <Skeleton label="shift briefing" />}
      {data && <>
        <p>Open cases and pending incidents. Reviews are overdue after {data.sla_minutes} minutes.</p>
        {data.cases.length ? <ul className="case-activity">{data.cases.map(entry => <li key={entry.case_id}>
          <button onClick={() => openCase(entry.case_id)}>View case #{entry.case_id}</button>
          <p>{entry.pending} pending · {entry.overdue} overdue</p>
        </li>)}</ul> : <p>No open cases.</p>}
        <h3>Recent handover notes</h3>
        {data.notes.length ? <ul className="case-activity">{data.notes.map(note => <li key={note.id}>
          <small>{note.actor} · {new Date(note.recorded_at).toLocaleString()}</small><p>{note.note}</p>
        </li>)}</ul> : <p>No handover notes.</p>}
      </>}
      <form className="control-form" onSubmit={event => void save(event)}>
        <label>Handover note<textarea name="note" maxLength={300} required /></label>
        <button disabled={saving}>Save handover</button>
      </form>
    </>}
  </details>
}

type Assignment = { assignee: string | null; name: string | null; reviewers: { id: string; name: string }[] }
export function IncidentAssignment({ id, token }: { id: number; token: string }) {
  const [open, setOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const path = `incidents/${id}/assignment`
  const { data, error, setError, refresh } = useOptionalData<Assignment>(path, token, open)

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    setSaving(true)
    try {
      await request(path, token, undefined, { user_id: fields.get('reviewer') || null })
      refresh()
    } catch (failure) { setError((failure as Error).message) }
    finally { setSaving(false) }
  }

  return <details className="panel control-form" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Assign incident</summary>
    {open && !data && !error && <Skeleton label="reviewers" />}
    {error && <Feedback retry={refresh}>{error}</Feedback>}
    {data && <form className="control-form" key={data.assignee ?? ''} onSubmit={event => void save(event)}>
      <p>Assigned reviewer · {data.name ?? 'Unassigned'}</p>
      <label>Reviewer<select name="reviewer" defaultValue={data.assignee ?? ''}>
        <option value="">Unassigned</option>
        {data.reviewers.map(member => <option value={member.id} key={member.id}>{member.name}</option>)}
      </select></label>
      <button disabled={saving}>Save assignment</button>
    </form>}
  </details>
}
