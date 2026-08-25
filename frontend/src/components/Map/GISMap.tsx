import React, { useEffect } from 'react';
import { MapContainer, TileLayer, Marker, Popup, Polyline, Circle, useMap } from 'react-leaflet';
import L from 'leaflet';
import type { Camera, TrajectoryResponse, HeatmapPoint } from '../../types';

// Fix standard Leaflet marker icons in React
delete (L.Icon.Default.prototype as any)._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon-2x.png',
  iconUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon.png',
  shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
});

// Custom Camera Node Radar Icon
const createCameraIcon = (cameraId: string, isActive: boolean) => {
  return L.divIcon({
    className: 'custom-camera-marker',
    html: `
      <div style="position: relative; width: 32px; height: 32px; display: flex; align-items: center; justify-content: center;">
        <div style="position: absolute; width: 32px; height: 32px; border-radius: 50%; background: ${isActive ? 'rgba(6, 182, 212, 0.25)' : 'rgba(239, 68, 68, 0.2)'}; animation: radar-pulse 2s infinite ease-in-out;"></div>
        <div style="width: 20px; height: 20px; border-radius: 50%; background: ${isActive ? '#06b6d4' : '#ef4444'}; border: 2px solid #ffffff; display: flex; align-items: center; justify-content: center; box-shadow: 0 0 10px ${isActive ? '#06b6d4' : '#ef4444'}; color: #fff; font-size: 9px; font-weight: 800;">
          ${cameraId.replace('CAM_', '')}
        </div>
      </div>
    `,
    iconSize: [32, 32],
    iconAnchor: [16, 16],
  });
};

// Custom Trajectory Waypoint Icon
const createWaypointIcon = (order: number, isObserved: boolean) => {
  const bg = isObserved ? '#38bdf8' : '#a855f7';
  return L.divIcon({
    className: 'custom-waypoint-marker',
    html: `
      <div style="width: 22px; height: 22px; border-radius: 50%; background: ${bg}; border: 2px solid #ffffff; display: flex; align-items: center; justify-content: center; box-shadow: 0 0 8px ${bg}; color: #000; font-size: 10px; font-weight: 900;">
        ${order}
      </div>
    `,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
  });
};

interface GISMapProps {
  cameras: Camera[];
  trajectory?: TrajectoryResponse | null;
  heatmapData?: HeatmapPoint[];
  showHeatmap?: boolean;
  selectedCameraId?: string | null;
  onSelectCamera?: (cameraId: string) => void;
}

// Helper component to auto-focus map bounds on trajectory or selected camera
const MapUpdater: React.FC<{
  trajectory?: TrajectoryResponse | null;
  cameras: Camera[];
  selectedCameraId?: string | null;
}> = ({ trajectory, cameras, selectedCameraId }) => {
  const map = useMap();

  useEffect(() => {
    if (trajectory && trajectory.trips.length > 0) {
      const activeTrip = trajectory.trips[0];
      if (activeTrip.nodes.length > 0) {
        const bounds = L.latLngBounds(
          activeTrip.nodes.map((n) => [n.latitude, n.longitude] as [number, number])
        );
        map.fitBounds(bounds, { padding: [50, 50], maxZoom: 15 });
      }
    } else if (selectedCameraId) {
      const cam = cameras.find((c) => c.camera_id === selectedCameraId);
      if (cam) {
        map.flyTo([cam.latitude, cam.longitude], 15, { duration: 1.2 });
      }
    }
  }, [trajectory, selectedCameraId, cameras, map]);

  return null;
};

export const GISMap: React.FC<GISMapProps> = ({
  cameras,
  trajectory,
  heatmapData = [],
  showHeatmap = false,
  selectedCameraId,
  onSelectCamera,
}) => {
  // Karur City Center Coordinates
  const defaultCenter: [number, number] = [10.9575, 78.0815];

  // Prepare Trajectory Path Coordinates
  let trajectoryCoords: [number, number][] = [];
  let trajectoryNodes: any[] = [];
  if (trajectory && trajectory.trips.length > 0) {
    const trip = trajectory.trips[0];
    trajectoryNodes = trip.nodes;
    trajectoryCoords = trip.nodes.map((n) => [n.latitude, n.longitude]);
  }

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', borderRadius: '12px', overflow: 'hidden' }}>
      <MapContainer
        center={defaultCenter}
        zoom={13}
        style={{ width: '100%', height: '100%' }}
        zoomControl={false}
      >
        {/* Dark Matter CartoDB Basemap */}
        <TileLayer
          attribution='&copy; <a href="https://carto.com/">CARTO</a>, OpenStreetMap'
          url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
        />

        <MapUpdater
          trajectory={trajectory}
          cameras={cameras}
          selectedCameraId={selectedCameraId}
        />

        {/* 1. Camera Node Markers */}
        {cameras.map((cam) => (
          <Marker
            key={cam.camera_id}
            position={[cam.latitude, cam.longitude]}
            icon={createCameraIcon(cam.camera_id, cam.status === 'ACTIVE')}
            eventHandlers={{
              click: () => onSelectCamera && onSelectCamera(cam.camera_id),
            }}
          >
            <Popup>
              <div style={{ minWidth: '160px', padding: '4px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                  <strong style={{ color: '#38bdf8', fontSize: '13px' }}>{cam.camera_id}</strong>
                  <span className={`badge ${cam.status === 'ACTIVE' ? 'badge-emerald' : 'badge-rose'}`}>
                    {cam.status}
                  </span>
                </div>
                <div style={{ fontSize: '12px', fontWeight: 600, color: '#f8fafc' }}>{cam.camera_name}</div>
                <div style={{ fontSize: '11px', color: '#94a3b8', marginTop: '2px' }}>{cam.location_name}</div>
                <div style={{ fontSize: '10px', color: '#64748b', marginTop: '4px', fontFamily: 'monospace' }}>
                  {cam.latitude.toFixed(4)}°N, {cam.longitude.toFixed(4)}°E
                </div>
              </div>
            </Popup>
          </Marker>
        ))}

        {/* 2. Trajectory Reconstructed Polyline */}
        {trajectoryCoords.length > 1 && (
          <>
            {/* Outer Glow Polyline */}
            <Polyline
              positions={trajectoryCoords}
              pathOptions={{
                color: '#06b6d4',
                weight: 8,
                opacity: 0.35,
                lineCap: 'round',
                lineJoin: 'round',
              }}
            />
            {/* Core Animated-Style Polyline */}
            <Polyline
              positions={trajectoryCoords}
              pathOptions={{
                color: '#38bdf8',
                weight: 4,
                opacity: 0.95,
                dashArray: '8, 8',
                lineCap: 'round',
              }}
            />
          </>
        )}

        {/* 3. Trajectory Waypoints */}
        {trajectoryNodes.map((node, idx) => (
          <Marker
            key={`traj-node-${idx}`}
            position={[node.latitude, node.longitude]}
            icon={createWaypointIcon(idx + 1, node.observation_type === 'OBSERVED')}
          >
            <Popup>
              <div style={{ minWidth: '180px', padding: '4px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                  <span style={{ fontSize: '11px', fontWeight: 700, color: node.observation_type === 'OBSERVED' ? '#38bdf8' : '#c084fc' }}>
                    STOP #{idx + 1}: {node.observation_type}
                  </span>
                  {node.ocr_confidence && (
                    <span className="badge badge-emerald">{(node.ocr_confidence * 100).toFixed(0)}% OCR</span>
                  )}
                </div>
                <div style={{ fontSize: '12px', fontWeight: 700, color: '#f8fafc' }}>{node.camera_name}</div>
                <div style={{ fontSize: '10px', color: '#94a3b8' }}>
                  {new Date(node.timestamp).toLocaleTimeString()} UTC
                </div>
              </div>
            </Popup>
          </Marker>
        ))}

        {/* 4. Spatial Heatmap Density Circles */}
        {showHeatmap &&
          heatmapData.map((pt, idx) => (
            <Circle
              key={`heat-${idx}`}
              center={[pt.latitude, pt.longitude]}
              radius={450 + pt.intensity * 600}
              pathOptions={{
                color: pt.intensity > 0.6 ? '#ef4444' : pt.intensity > 0.3 ? '#f59e0b' : '#3b82f6',
                fillColor: pt.intensity > 0.6 ? '#ef4444' : pt.intensity > 0.3 ? '#f59e0b' : '#3b82f6',
                fillOpacity: 0.25 + pt.intensity * 0.3,
                weight: 1,
              }}
            />
          ))}
      </MapContainer>

      {/* Floating Legend */}
      <div
        style={{
          position: 'absolute',
          bottom: '12px',
          left: '12px',
          background: 'rgba(15, 23, 42, 0.85)',
          padding: '8px 12px',
          borderRadius: '8px',
          border: '1px solid rgba(51, 65, 85, 0.6)',
          fontSize: '11px',
          display: 'flex',
          gap: '12px',
          alignItems: 'center',
          backdropFilter: 'blur(8px)',
          zIndex: 400,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
          <div style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#06b6d4' }} />
          <span>Observed Camera</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
          <div style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#a855f7' }} />
          <span>Inferred Node</span>
        </div>
        {showHeatmap && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
            <div style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#ef4444' }} />
            <span>High Density</span>
          </div>
        )}
      </div>
    </div>
  );
};
