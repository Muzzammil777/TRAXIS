import React, { useState } from 'react';
import type { Camera, Detection, AlertEntry, MacroAnalytics } from '../types';
import { GISMap } from '../components/Map/GISMap';
import { Video, ShieldAlert, Eye, Car } from 'lucide-react';

interface DashboardPageProps {
  cameras: Camera[];
  recentDetections: Detection[];
  activeAlerts: AlertEntry[];
  analytics: MacroAnalytics | null;
  onSelectPlate: (plate: string) => void;
}

export const DashboardPage: React.FC<DashboardPageProps> = ({
  cameras,
  recentDetections,
  activeAlerts,
  analytics,
  onSelectPlate,
}) => {
  const [selectedCameraId, setSelectedCameraId] = useState<string | null>(null);
  const [showHeatmap, setShowHeatmap] = useState<boolean>(false);

  return (
    <div style={{ padding: '0 16px 16px 16px', display: 'flex', flexDirection: 'column', gap: '14px', flex: 1 }}>
      {/* 1. Top Metrics Bar */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px' }}>
        <div className="glass-panel" style={{ padding: '14px 16px', display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{ background: 'rgba(56, 189, 248, 0.15)', padding: '10px', borderRadius: '10px', color: '#38bdf8' }}>
            <Car size={22} />
          </div>
          <div>
            <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: 600 }}>
              Detections Today
            </div>
            <div style={{ fontSize: '20px', fontWeight: 800, color: '#f8fafc', marginTop: '2px' }}>
              {analytics?.total_detections_today ?? 77}
            </div>
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '14px 16px', display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{ background: 'rgba(16, 185, 129, 0.15)', padding: '10px', borderRadius: '10px', color: '#10b981' }}>
            <Eye size={22} />
          </div>
          <div>
            <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: 600 }}>
              Unique Vehicles
            </div>
            <div style={{ fontSize: '20px', fontWeight: 800, color: '#f8fafc', marginTop: '2px' }}>
              {analytics?.unique_vehicles_today ?? 50}
            </div>
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '14px 16px', display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{ background: 'rgba(6, 182, 212, 0.15)', padding: '10px', borderRadius: '10px', color: '#06b6d4' }}>
            <Video size={22} />
          </div>
          <div>
            <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: 600 }}>
              Active Camera Nodes
            </div>
            <div style={{ fontSize: '20px', fontWeight: 800, color: '#f8fafc', marginTop: '2px' }}>
              {cameras.length}/4 Active
            </div>
          </div>
        </div>

        <div className={`glass-panel ${activeAlerts.length > 0 ? 'alert-flashing' : ''}`} style={{ padding: '14px 16px', display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{ background: 'rgba(239, 68, 68, 0.15)', padding: '10px', borderRadius: '10px', color: '#ef4444' }}>
            <ShieldAlert size={22} />
          </div>
          <div>
            <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: 600 }}>
              Blacklist Alerts
            </div>
            <div style={{ fontSize: '20px', fontWeight: 800, color: activeAlerts.length > 0 ? '#ef4444' : '#f8fafc', marginTop: '2px' }}>
              {activeAlerts.length} Flagged
            </div>
          </div>
        </div>
      </div>

      {/* 2. Main Grid: Map & Live Detections + 4-Camera Video Feeds */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 340px', gap: '14px', flex: 1, minHeight: '440px' }}>
        {/* Center GIS Map Container */}
        <div className="glass-panel" style={{ position: 'relative', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
          {/* Map Header Overlay */}
          <div style={{ padding: '12px 16px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid rgba(51, 65, 85, 0.4)', background: 'rgba(15, 23, 42, 0.6)', zIndex: 500 }}>
            <div>
              <span style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>
                Karur City Road Network GIS Grid
              </span>
              <span style={{ fontSize: '11px', color: '#94a3b8', marginLeft: '10px' }}>
                4 Logical Nodes (A: Gandhigramam, B: Sungagate, C: Thanthonimalai, D: Karur)
              </span>
            </div>
            <button
              onClick={() => setShowHeatmap(!showHeatmap)}
              style={{
                background: showHeatmap ? 'rgba(239, 68, 68, 0.2)' : 'rgba(51, 65, 85, 0.5)',
                border: `1px solid ${showHeatmap ? '#ef4444' : 'rgba(71, 85, 105, 0.5)'}`,
                color: showHeatmap ? '#f87171' : '#cbd5e1',
                padding: '4px 10px',
                borderRadius: '6px',
                fontSize: '11px',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              {showHeatmap ? '● Heatmap: ON' : '○ Heatmap: OFF'}
            </button>
          </div>

          <div style={{ flex: 1, minHeight: '380px' }}>
            <GISMap
              cameras={cameras}
              heatmapData={analytics?.heatmap_data ?? []}
              showHeatmap={showHeatmap}
              selectedCameraId={selectedCameraId}
              onSelectCamera={(cid) => setSelectedCameraId(cid)}
            />
          </div>
        </div>

        {/* Real-Time Live Detection Ticker */}
        <div className="glass-panel" style={{ display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
          <div style={{ padding: '12px 16px', borderBottom: '1px solid rgba(51, 65, 85, 0.4)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <div style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#06b6d4', boxShadow: '0 0 8px #06b6d4' }} />
              <span style={{ fontSize: '13px', fontWeight: 700, color: '#f8fafc' }}>Live ANPR Feed</span>
            </div>
            <span style={{ fontSize: '11px', color: '#64748b' }}>WebSocket</span>
          </div>

          <div style={{ flex: 1, overflowY: 'auto', padding: '10px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {recentDetections.length === 0 ? (
              <div style={{ textAlign: 'center', color: '#64748b', fontSize: '12px', marginTop: '40px' }}>
                Waiting for incoming vehicle detections...
              </div>
            ) : (
              recentDetections.slice(0, 25).map((det) => (
                <div
                  key={det.detection_id}
                  onClick={() => onSelectPlate(det.plate_number)}
                  style={{
                    background: 'rgba(30, 41, 59, 0.5)',
                    border: '1px solid rgba(51, 65, 85, 0.5)',
                    borderRadius: '8px',
                    padding: '10px 12px',
                    cursor: 'pointer',
                    transition: 'all 0.15s ease',
                  }}
                  onMouseEnter={(e) => (e.currentTarget.style.borderColor = 'rgba(56, 189, 248, 0.5)')}
                  onMouseLeave={(e) => (e.currentTarget.style.borderColor = 'rgba(51, 65, 85, 0.5)')}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <span style={{ fontFamily: 'monospace', fontWeight: 800, fontSize: '13px', color: '#38bdf8' }}>
                        {det.plate_number}
                      </span>
                      <span className="badge badge-cyan">{det.vehicle_type}</span>
                    </div>
                    <span className="badge badge-emerald">
                      {(det.ocr_confidence * 100).toFixed(0)}%
                    </span>
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '6px', fontSize: '11px', color: '#94a3b8' }}>
                    <span>{det.camera_name || det.camera_id}</span>
                    <span>{new Date(det.timestamp).toLocaleTimeString()}</span>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* 3. 4-Camera Live Stream Video Grid */}
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
          <div style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Video size={16} color="#38bdf8" />
            <span>4-Camera Live Multi-Stream Ingestion Grid</span>
          </div>
          <span style={{ fontSize: '11px', color: '#94a3b8' }}>
            Smartphone IP Stream / Recorded Video / CCTV Inputs
          </span>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px' }}>
          {cameras.map((cam) => (
            <div
              key={cam.camera_id}
              className="glass-panel"
              style={{
                overflow: 'hidden',
                position: 'relative',
                borderRadius: '10px',
                border: selectedCameraId === cam.camera_id ? '2px solid #38bdf8' : '1px solid rgba(51, 65, 85, 0.6)',
              }}
            >
              {/* Stream Video Header */}
              <div style={{ padding: '8px 12px', background: 'rgba(15, 23, 42, 0.85)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <strong style={{ fontSize: '12px', color: '#f8fafc' }}>{cam.camera_id}</strong>
                  <span style={{ fontSize: '11px', color: '#94a3b8', marginLeft: '6px' }}>{cam.camera_name}</span>
                </div>
                <span className={`badge ${cam.status === 'ACTIVE' ? 'badge-emerald' : 'badge-rose'}`}>
                  {cam.status}
                </span>
              </div>

              {/* Stream Frame Image */}
              <div style={{ position: 'relative', height: '160px', background: '#090d16', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <img
                  src={`http://localhost:8000/api/v1/stream/${cam.camera_id}/feed`}
                  alt={cam.camera_name}
                  style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                  onError={(e) => {
                    (e.target as any).src = 'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%" viewBox="0 0 200 120"><rect fill="%230f172a" width="200" height="120"/><text fill="%2394a3b8" x="50%" y="50%" dominant-baseline="middle" text-anchor="middle" font-size="12">CONNECTING STREAM...</text></svg>';
                  }}
                />
                {/* Live FPS Badge */}
                <div style={{ position: 'absolute', bottom: '6px', right: '6px', background: 'rgba(0,0,0,0.7)', padding: '2px 6px', borderRadius: '4px', fontSize: '10px', color: '#34d399', fontFamily: 'monospace' }}>
                  12 FPS • {cam.stream_type}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
