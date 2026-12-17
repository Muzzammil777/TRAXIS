import { useEffect, useState } from 'react'
import { readJson, request } from './api'
import { Feedback } from './feedback'
import { AccessForm } from './operations'

type Revision = { id: number; corrected: string; corrected_at: string; reviewer: string; reason: string }

export function Corrections({ id, access, unlock }: {
  id: number; access?: string; unlock: (token: string) => Promise<void>
}) {
  const [open, setOpen] = useState(false)
  const [history, setHistory] = useState<Revision[]>()
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const [busy, setBusy] = useState(false)
  const path = `sightings/${id}/corrections`
  useEffect(() => {
    if (!open || !access) return
    const controller = new AbortController()
    setError('')
    setHistory(undefined)
    readJson<Revision[]>(path, access, controller.signal)
      .then(rows => { if (!controller.signal.aborted) setHistory(rows) })
      .catch(err => { if (!controller.signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [path, open, access, retry])
  return <details className="corrections" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>Plate corrections</summary>
    {open && (!access ? <AccessForm permission="review" label="Review access token" purpose="Unlock the reviewer record." unlock={unlock} /> :
      <form className="control-form" onSubmit={async event => {
        event.preventDefault()
        if (busy || !history) return
        const form = event.currentTarget
        const fields = new FormData(form)
        setBusy(true)
        setError('')
        try {
          const reply = await request(path, access, undefined, {
            plate: fields.get('plate'), reason: fields.get('reason'), previous_id: history[0]?.id ?? null,
          })
          setHistory(await reply.json())
          form.reset()
        } catch (err) { setError((err as Error).message) }
        finally { setBusy(false) }
      }}>
        <p>Reviewer annotations keep the original OCR, case decisions and watchlist matches intact.</p>
        {error && <Feedback retry={() => setRetry(n => n + 1)}>{error}</Feedback>}
        {!history && !error && <p role="status">Loading corrections…</p>}
        {history?.map(row => <div key={row.id}><strong>{row.corrected}</strong>
          <p>{row.reason}</p><small>{row.reviewer} · {new Date(row.corrected_at).toLocaleString()}</small></div>)}
        <label>Corrected plate<input name="plate" required maxLength={32} /></label>
        <label>Correction reason<textarea name="reason" required maxLength={300} /></label>
        <button disabled={busy || !history}>Record correction</button>
      </form>)}
  </details>
}
