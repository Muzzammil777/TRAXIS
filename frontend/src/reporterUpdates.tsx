import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { readJson, request } from './api'
import { Feedback } from './feedback'

const kinds = {
  more_information: 'Additional information', withdrawal_requested: 'Withdrawal requested',
  recovery_requested: 'Recovery reported',
}
type Entry = { id: number; kind: keyof typeof kinds; note: string; submitted_at: string }

export function ReporterUpdates({ path, token, issueCode }: { path: string; token: string; issueCode?: string }) {
  const [open, setOpen] = useState(false)
  const [updates, setUpdates] = useState<Entry[]>([])
  const [attachments, setAttachments] = useState<{ id: number; kind: string }[]>([])
  const [code, setCode] = useState('')
  const [enabled, setEnabled] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    readJson<Entry[]>(`citizen/${path}/updates`, token, controller.signal)
      .then(value => { if (!controller.signal.aborted) setUpdates(value) })
      .catch(failure => { if (!controller.signal.aborted) setError(failure.message) })
    readJson<{ id: number; kind: string }[]>(`citizen/${path}/attachments`, token, controller.signal)
      .then(value => { if (!controller.signal.aborted) setAttachments(value) }).catch(() => {})
    if (issueCode) readJson<{ enabled: boolean }>('citizen/availability', '', controller.signal)
      .then(value => { if (!controller.signal.aborted) setEnabled(value.enabled) }).catch(() => {})
    return () => controller.abort()
  }, [open, path, token, issueCode])

  async function issue(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setCode('')
    try {
      const response = await request(`citizen/${issueCode}/access-code`, token, undefined, { contact_verified: true })
      const result: { code: string } = await response.json()
      setCode(result.code)
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  return <details className="panel control-form" onToggle={event => {
    setOpen(event.currentTarget.open)
    if (!event.currentTarget.open) setCode('')
  }}>
    <summary>Reporter updates</summary>
    {error && <Feedback>{error}</Feedback>}
    {open && <>
      {updates.length ? <ul className="case-activity">{updates.map(update => <li key={update.id}>
        <small>{kinds[update.kind]} · {new Date(update.submitted_at).toLocaleString()}</small>
        <p>{update.note}</p>
      </li>)}</ul> : <p>No updates from the reporter.</p>}
      {attachments.map(asset => <button type="button" key={asset.id} onClick={async () => {
        try {
          const response = await request(`citizen/attachments/${asset.id}/evidence`, token)
          const url = URL.createObjectURL(await response.blob())
          const link = document.createElement('a')
          link.href = url
          link.download = `traxis-reporter-attachment-${asset.id}.jpg`
          link.click()
          setTimeout(() => URL.revokeObjectURL(url), 1000)
        } catch (failure) { setError((failure as Error).message) }
      }}>Download {asset.kind === 'vehicle_photo' ? 'vehicle photo' : 'document scan'} #{asset.id}</button>)}
      {issueCode && enabled && <form className="control-form" onSubmit={event => void issue(event)}>
        <label className="checkbox"><input type="checkbox" required /> I verified the reporter’s contact.</label>
        <button disabled={busy}>Issue a report tracking code</button>
      </form>}
      {code && <p>Share this one-time code with the verified reporter. It expires in ten minutes. <strong>{code}</strong></p>}
    </>}
  </details>
}
