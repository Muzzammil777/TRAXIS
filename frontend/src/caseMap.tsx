import { useEffect, useMemo, useRef, useState } from 'react'
import { LngLatBounds, Map as MapLibreMap, Marker, NavigationControl } from 'maplibre-gl'
import type { Sighting } from './api'
import { mapStyle } from './mapSetup'
const configuredZoom = Number(import.meta.env.VITE_CASE_MAP_ZOOM || 14)
const zoom = Number.isFinite(configuredZoom) && configuredZoom >= 0 && configuredZoom <= 20 ? configuredZoom : 14

type Coordinates = [longitude: number, latitude: number]
type MarkerGroup = { coordinates: Coordinates; observations: { id: number; number: number; camera: string }[] }
export type MapSelection = { id: number; focus: boolean }

function initialCenter(): Coordinates | undefined {
  const setting = import.meta.env.VITE_CASE_MAP_CENTER?.trim()
  if (!setting) return
  const parts = setting.split(',')
  if (parts.length !== 2 || parts.some((part: string) => !part.trim())) return
  const [lon, lat] = parts.map(Number)
  if (Number.isFinite(lon) && Math.abs(lon) <= 180 && Number.isFinite(lat) && Math.abs(lat) <= 85) return [lon, lat]
}

type MapEntry = Pick<Sighting, 'id' | 'camera' | 'latitude' | 'longitude'>
export type SightingConnection = [Coordinates, Coordinates]

export default function CaseMap({ entries, selection, select, label = 'Confirmed camera positions',
  fallbackHelp = 'You can still use the timeline.', connections }: {
  entries: MapEntry[]
  selection: MapSelection | null
  select: (id: number) => void
  label?: string
  fallbackHelp?: string
  connections?: SightingConnection[]
}) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const buttons = useRef(new Map<number, HTMLButtonElement>())
  const [status, setStatus] = useState<'loading' | 'ready' | 'basemap' | 'graphics'>('loading')
  const groups = useMemo(() => {
    const byPosition = new Map<string, MarkerGroup>()
    entries.forEach((entry, index) => {
      if (entry.longitude === null || entry.latitude === null) return
      const key = `${entry.longitude},${entry.latitude}`
      const group = byPosition.get(key) ?? { coordinates: [entry.longitude, entry.latitude], observations: [] }
      group.observations.push({ id: entry.id, number: index + 1, camera: entry.camera })
      byPosition.set(key, group)
    })
    return [...byPosition.values()]
  }, [entries])

  useEffect(() => {
    if (!container.current || !groups.length) return
    setStatus('loading')
    const center = connections === undefined ? initialCenter() : undefined
    let view: MapLibreMap
    try {
      view = new MapLibreMap({
        container: container.current, style: mapStyle, center: center ?? groups[0].coordinates, zoom,
        attributionControl: { compact: false }, hash: false,
        transformRequest: url => ({ url, credentials: 'same-origin', referrerPolicy: 'no-referrer' }),
        dragRotate: false, pitchWithRotate: false,
      })
    } catch {
      setStatus('graphics')
      return
    }
    map.current = view
    let failed = false
    const timeout = window.setTimeout(() => setStatus(current => current === 'loading' ? 'basemap' : current), 15000)
    if (connections?.length) view.on('style.load', () => {
      view.addSource('observed-sightings', {
        type: 'geojson',
        data: { type: 'Feature', properties: {}, geometry: { type: 'MultiLineString', coordinates: connections } },
      })
      view.addLayer({
        id: 'observed-sighting-links', type: 'line', source: 'observed-sightings',
        paint: { 'line-color': '#16958e', 'line-width': 3, 'line-dasharray': [2, 1.5] },
      })
    })
    view.on('error', () => {
      const useFallback = !failed && !!connections?.length && !view.getSource('observed-sightings')
      failed = true
      setStatus('basemap')
      if (useFallback) view.setStyle({ version: 8, sources: {}, layers: [] })
    })
    view.on('webglcontextlost', () => setStatus('graphics'))
    view.on('idle', () => {
      if (!failed && view.isStyleLoaded()) {
        window.clearTimeout(timeout)
        setStatus('ready')
      }
    })
    view.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    if (!center && groups.length > 1) {
      const bounds = new LngLatBounds()
      groups.forEach(group => bounds.extend(group.coordinates))
      view.fitBounds(bounds, { padding: 46, maxZoom: zoom + 1, duration: 0 })
    }
    const markers = groups.map(group => {
      const element = document.createElement('div')
      element.className = 'case-map-marker'
      element.setAttribute('role', 'group')
      element.setAttribute('aria-label', group.observations.length > 1 ? 'Sightings at the same camera position' : 'Camera position')
      for (const observation of group.observations) {
        const button = document.createElement('button')
        button.type = 'button'
        button.className = 'map-pin'
        button.textContent = String(observation.number)
        button.setAttribute('aria-label', `Sighting ${observation.number}: ${observation.camera}`)
        button.setAttribute('aria-pressed', 'false')
        button.title = observation.camera
        button.addEventListener('click', event => {
          event.stopPropagation()
          select(observation.id)
        })
        element.appendChild(button)
        buttons.current.set(observation.id, button)
      }
      return new Marker({ element, anchor: 'center' }).setLngLat(group.coordinates).addTo(view)
    })
    return () => {
      window.clearTimeout(timeout)
      markers.forEach(marker => marker.remove())
      buttons.current.clear()
      map.current = null
      view.remove()
    }
  }, [groups, select, connections])

  useEffect(() => {
    buttons.current.forEach((button, id) => button.setAttribute('aria-pressed', String(id === selection?.id)))
    const view = map.current
    if (!selection?.focus || !view) return
    const group = groups.find(item => item.observations.some(entry => entry.id === selection.id))
    if (!group) return
    if (groups.length === 1) {
      view.easeTo({ center: group.coordinates, zoom: Math.max(zoom, view.getZoom()) })
      return
    }
    // Center the selected pin without sending the other observations outside a narrow panel.
    const origin = view.project(group.coordinates)
    const area = view.getContainer()
    const marginX = Math.max(1, area.clientWidth / 2 - 36)
    const marginY = Math.max(1, area.clientHeight / 2 - 36)
    const scale = Math.max(1, ...groups.map(item => {
      const position = view.project(item.coordinates)
      return Math.max(Math.abs(position.x - origin.x) / marginX, Math.abs(position.y - origin.y) / marginY)
    }))
    view.easeTo({ center: group.coordinates, zoom: view.getZoom() - Math.log2(scale), duration: 250 })
  }, [groups, selection])

  if (!groups.length) return <p>No confirmed camera locations are mapped.</p>
  return <figure className="case-map" aria-label={label}>
    <div ref={container} className="case-map-canvas" />
    {status !== 'ready' && <p className="case-map-status" role="status">
      {status === 'graphics' ? `Map unavailable. This browser could not use WebGL. ${fallbackHelp}`
        : status === 'basemap' ? `Basemap unavailable. Check your connection. ${fallbackHelp}`
          : 'Loading the basemap…'}
    </p>}
  </figure>
}
