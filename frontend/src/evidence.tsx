import { Skeleton } from './feedback'
import { useEffect, useState } from 'react'
import { readWithDeadline } from './api'

export function confidence(score: number | null) {
  return score === null ? 'Unavailable' : `${(score * 100).toFixed(1)}%`
}

export function EvidenceImage({ id, token, kind }: { id: number; token: string; kind: 'vehicle' | 'plate' }) {
  const [url, setUrl] = useState('')
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    let objectUrl: string | undefined
    readWithDeadline(`sightings/${id}/evidence/${kind}`, token, controller.signal, response => response.blob())
      .then(blob => {
        if (!controller.signal.aborted) {
          objectUrl = URL.createObjectURL(blob)
          setUrl(objectUrl)
        }
      })
      .catch(() => { if (!controller.signal.aborted) setFailed(true) })
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [id, token, kind, attempt])
  return (
    <div className={`image-stage ${kind}`}>
      {url ? <img src={url} alt={kind === 'vehicle' ? 'Vehicle evidence' : 'License plate crop'} />
        : failed ? <div role="alert">Image unavailable. <button onClick={() => {
          setFailed(false)
          setAttempt(value => value + 1)
        }}>Retry image</button></div>
          : <Skeleton layout="image" label={kind + " image"} />}
    </div>
  )
}

