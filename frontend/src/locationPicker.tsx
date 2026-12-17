import { Feedback } from './feedback'
import { useEffect, useRef, useState } from 'react'
import { Map as MapLibreMap, Marker, NavigationControl } from 'maplibre-gl'
import { mapStyle } from './mapSetup'

export type Point = [longitude: number, latitude: number]
type Place = { label: string; point: Point }
const searchUrl = import.meta.env.VITE_LOCATION_SEARCH_URL || 'https://nominatim.openstreetmap.org/search'
const searches = new Map<string, Place[]>()
let lastSearch = 0

function toMapPoint(longitude: string, latitude: string): Point | null {
  if (!longitude.trim() || !latitude.trim()) return null
  const lon = Number(longitude)
  const lat = Number(latitude)
  return Number.isFinite(lon) && Math.abs(lon) <= 180 && Number.isFinite(lat) && Math.abs(lat) <= 85 ? [lon, lat] : null
}

export default function LocationPicker({ longitude, latitude, onPick }: {
  longitude: string; latitude: string; onPick: (point: Point, label?: string) => void
}) {
  const point = toMapPoint(longitude, latitude)
  const element = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const marker = useRef<Marker | null>(null)
  const initialPoint = useRef(point)
  const pending = useRef<AbortController | null>(null)
  const [query, setQuery] = useState('')
  const [places, setPlaces] = useState<Place[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [mapError, setMapError] = useState('')

  useEffect(() => {
    if (!element.current) return
    let view: MapLibreMap
    try {
      view = new MapLibreMap({
        container: element.current, style: mapStyle, center: initialPoint.current ?? [0, 20],
        zoom: initialPoint.current ? 14 : 2, dragRotate: false, pitchWithRotate: false,
        transformRequest: url => ({ url, credentials: 'same-origin', referrerPolicy: 'no-referrer' }),
      })
    } catch {
      setMapError('Map unavailable. Choose a search result or enter the coordinates below.')
      return
    }
    map.current = view
    view.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    view.on('click', event => {
      const { lng, lat } = event.lngLat.wrap()
      onPick([lng, Math.min(85, Math.max(-85, lat))])
    })
    view.on('error', () => setMapError('Map tiles could not load. Search and manual coordinates are still available.'))
    return () => {
      marker.current?.remove()
      marker.current = null
      view.remove()
      map.current = null
    }
  }, [onPick])

  useEffect(() => {
    if (!map.current || !point) {
      marker.current?.remove()
      marker.current = null
      return
    }
    if (!marker.current) {
      const pin = document.createElement('span')
      pin.className = 'location-map-pin'
      pin.setAttribute('role', 'img')
      pin.setAttribute('aria-label', 'Selected location')
      marker.current = new Marker({ element: pin }).setLngLat(point).addTo(map.current)
    } else marker.current.setLngLat(point)
  }, [point?.[0], point?.[1]])

  useEffect(() => () => pending.current?.abort(), [])

  async function search() {
    const text = query.trim()
    if (!text || busy) return
    setError('')
    setPlaces(null)
    const key = text.toLocaleLowerCase()
    const cached = searches.get(key)
    if (cached) {
      setPlaces(cached)
      return
    }
    if (Date.now() - lastSearch < 1000) {
      setError('Wait a moment before searching again.')
      return
    }
    lastSearch = Date.now()
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    try {
      const url = new URL(searchUrl)
      url.search = new URLSearchParams({ q: text, format: 'jsonv2', limit: '6' }).toString()
      const response = await fetch(url, { credentials: 'omit', referrerPolicy: 'strict-origin-when-cross-origin',
        signal: controller.signal })
      if (!response.ok) throw new Error()
      const results: { display_name: string; lon: string; lat: string }[] = await response.json()
      const matches: Place[] = []
      for (const result of results) {
        const coordinates = toMapPoint(result.lon, result.lat)
        if (coordinates) matches.push({ label: result.display_name, point: coordinates })
      }
      if (searches.size >= 50) searches.clear()
      searches.set(key, matches)
      setPlaces(matches)
    } catch {
      if (!controller.signal.aborted) setError('Location search is unavailable. You can still place a pin or enter coordinates.')
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  return <section className="location-picker" aria-label="Location search and map">
    <div className="location-search">
      <label>Search for a place<input value={query} maxLength={160} placeholder="Street, landmark or town"
        onChange={event => setQuery(event.target.value)} onKeyDown={event => {
          if (event.key === 'Enter') { event.preventDefault(); void search() }
        }} /></label>
      <button type="button" disabled={busy || !query.trim()} onClick={() => void search()}>{busy ? 'Searching…' : 'Search'}</button>
    </div>
    {error && <Feedback>{error}</Feedback>}
    {places && (places.length ? <ul className="location-results" aria-label="Location search results">
      {places.map(place => <li key={`${place.label}/${place.point}`}>
        <button type="button" onClick={() => {
          onPick(place.point, place.label)
          map.current?.jumpTo({ center: place.point, zoom: 15 })
        }}>{place.label}</button>
      </li>)}
    </ul> : <p role="status">No matching places found.</p>)}
    <p>Choose a result or click the map to place the pin. You can adjust the pin by clicking a different spot.</p>
    <div ref={element} className="location-map-canvas" aria-label="Location map" />
    {mapError && <p role="status">{mapError}</p>}
    <small>Search data © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a></small>
  </section>
}
