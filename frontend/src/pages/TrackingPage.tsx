import React, { useState, useEffect } from 'react';
import type { Camera, TrajectoryResponse, Vehicle } from '../types';
import { api } from '../services/api';
import { GISMap } from '../components/Map/GISMap';
import { Search, Navigation, Clock, Gauge, Route, AlertTriangle } from 'lucide-react';

interface TrackingPageProps {
  cameras: Camera[];
  initialPlate?: string;
}

export const TrackingPage: React.FC<TrackingPageProps> = ({ cameras, initialPlate }) => {
  const [searchQuery, setSearchQuery] = useState<string>(initialPlate || 'TN38AB1234');
  const [trajectory, setTrajectory] = useState<TrajectoryResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [recentVehicles, setRecentVehicles] = useState<Vehicle[]>([]);

  useEffect(() => {
    // Load recent vehicles for quick autocomplete chips
    api.getVehicles(undefined, 0, 8).then(setRecentVehicles).catch(() => {});
  }, []);

  useEffect(() => {
    if (initialPlate) {
      setSearchQuery(initialPlate);
      handleSearch(initialPlate);
    } else {
      handleSearch('TN38AB1234');
    }
  }, [initialPlate]);

  const handleSearch = async (plateToSearch?: string) => {
    const target = (plateToSearch || searchQuery).trim().toUpperCase();
    if (!target) return;

    setLoading(true);
    setError(null);
    try {
      const res = await api.getTrajectory(target);
      setTrajectory(res);
    } catch (err: any) {
      setTrajectory(null);
      setError(err.response?.data?.detail || `No trajectory found for ${target}`);
    } finally {
      setLoading(false);
    }
  };

  const activeTrip = trajectory?.trips?.[0] || null;

  return (
    <div style={{ padding: '0 16px 16px 16px', display: 'flex', flexDirection: 'column', gap: '14px', flex: 1 }}>
      {/* 1. Search Bar & Quick Chips */}
      <div className="glass-panel" style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <div style={{ flex: 1, position: 'relative', display: 'flex', alignItems: 'center' }}>
            <Search size={18} color="#94a3b8" style={{ position: 'absolute', left: '14px' }} />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
              placeholder="Enter Indian License Plate (e.g. TN38AB1234, TN47AB9999, 22BH4500AB)..."
              style={{
                width: '100%',
                background: 'rgba(15, 23, 42, 0.8)',
                border: '1px solid rgba(51, 65, 85, 0.8)',
                borderRadius: '8px',
                padding: '12px 14px 12px 42px',
                color: '#f8fafc',
                fontSize: '14px',
                fontFamily: 'monospace',
                fontWeight: 600,
                outline: 'none',
              }}
            />
          </div>
          <button
            onClick={() => handleSearch()}
            disabled={loading}
            style={{
              background: 'linear-gradient(135deg, #06b6d4, #3b82f6)',
              color: '#ffffff',
              border: 'none',
              borderRadius: '8px',
              padding: '12px 24px',
              fontSize: '13px',
              fontWeight: 700,
              cursor: 'pointer',
              boxShadow: '0 4px 14px rgba(6, 182, 212, 0.3)',
            }}
          >
            {loading ? 'Reconstructing...' : 'Track Trajectory'}
          </button>
        </div>

        {/* Quick Suggestion Chips */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <span style={{ fontSize: '11px', color: '#94a3b8', fontWeight: 600 }}>Quick Select:</span>
          {recentVehicles.map((v) => (
            <button
              key={v.vehicle_id}
              onClick={() => {
                setSearchQuery(v.plate_number);
                handleSearch(v.plate_number);
              }}
              style={{
                background: searchQuery === v.plate_number ? 'rgba(6, 182, 212, 0.2)' : 'rgba(30, 41, 59, 0.6)',
                border: `1px solid ${searchQuery === v.plate_number ? '#06b6d4' : 'rgba(51, 65, 85, 0.6)'}`,
                color: searchQuery === v.plate_number ? '#38bdf8' : '#cbd5e1',
                padding: '4px 10px',
                borderRadius: '6px',
                fontSize: '11px',
                fontFamily: 'monospace',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              {v.plate_number} ({v.vehicle_type})
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="glass-panel" style={{ padding: '14px', background: 'rgba(239, 68, 68, 0.15)', borderColor: 'rgba(239, 68, 68, 0.4)', color: '#f87171', fontSize: '13px', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <AlertTriangle size={18} />
          <span>{error}</span>
        </div>
      )}

      {/* 2. Trajectory Reconstructed Details Bar */}
      {trajectory && activeTrip && (
        <div className="glass-panel" style={{ padding: '16px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '14px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <span style={{ fontSize: '20px', fontWeight: 900, fontFamily: 'monospace', color: '#38bdf8' }}>
                {trajectory.plate_number}
              </span>
              <span className="badge badge-cyan">{trajectory.vehicle_type}</span>
              <span className="badge badge-emerald">{trajectory.total_detections} Detections</span>
            </div>
            <div style={{ fontSize: '12px', color: '#94a3b8', marginTop: '4px' }}>
              Persistent Identity: <span style={{ fontFamily: 'monospace', color: '#cbd5e1' }}>{trajectory.vehicle_id}</span>
            </div>
          </div>

          {/* Route Summary Badge */}
          <div style={{ background: 'rgba(30, 41, 59, 0.8)', padding: '10px 16px', borderRadius: '8px', border: '1px solid rgba(56, 189, 248, 0.3)', display: 'flex', alignItems: 'center', gap: '12px' }}>
            <Route size={20} color="#38bdf8" />
            <div>
              <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: 600 }}>Reconstructed Route</div>
              <div style={{ fontSize: '15px', fontWeight: 800, color: '#f8fafc', letterSpacing: '0.5px' }}>
                {activeTrip.route_summary}
              </div>
            </div>
          </div>

          {/* Travel Stats */}
          <div style={{ display: 'flex', gap: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Navigation size={18} color="#10b981" />
              <div>
                <div style={{ fontSize: '10px', color: '#94a3b8' }}>TOTAL DISTANCE</div>
                <div style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>
                  {activeTrip.total_distance_km} km
                </div>
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Clock size={18} color="#f59e0b" />
              <div>
                <div style={{ fontSize: '10px', color: '#94a3b8' }}>DURATION</div>
                <div style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>
                  {activeTrip.total_duration_minutes} mins
                </div>
              </div>
            </div>

            {activeTrip.average_speed_kmh && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Gauge size={18} color="#06b6d4" />
                <div>
                  <div style={{ fontSize: '10px', color: '#94a3b8' }}>EST. SPEED</div>
                  <div style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>
                    {activeTrip.average_speed_kmh} km/h
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* 3. Side-by-Side: Chronological Timeline & GIS Trajectory Map */}
      <div style={{ display: 'grid', gridTemplateColumns: '380px 1fr', gap: '14px', flex: 1, minHeight: '480px' }}>
        {/* Activity Timeline List */}
        <div className="glass-panel" style={{ display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
          <div style={{ padding: '12px 16px', borderBottom: '1px solid rgba(51, 65, 85, 0.4)', fontSize: '13px', fontWeight: 700, color: '#f8fafc' }}>
            Chronological Activity Timeline
          </div>

          <div style={{ flex: 1, overflowY: 'auto', padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
            {!activeTrip ? (
              <div style={{ textAlign: 'center', color: '#64748b', fontSize: '12px', marginTop: '60px' }}>
                Enter a license plate to view chronological activity & trajectory.
              </div>
            ) : (
              activeTrip.nodes.map((node, idx) => (
                <div
                  key={idx}
                  style={{
                    position: 'relative',
                    paddingLeft: '28px',
                    borderLeft: idx < activeTrip.nodes.length - 1 ? '2px solid rgba(56, 189, 248, 0.3)' : '2px solid transparent',
                  }}
                >
                  {/* Waypoint Dot */}
                  <div
                    style={{
                      position: 'absolute',
                      left: '-8px',
                      top: '0px',
                      width: '14px',
                      height: '14px',
                      borderRadius: '50%',
                      background: node.observation_type === 'OBSERVED' ? '#38bdf8' : '#a855f7',
                      border: '2px solid #0f172a',
                    }}
                  />

                  {/* Node Card */}
                  <div
                    style={{
                      background: 'rgba(30, 41, 59, 0.6)',
                      border: '1px solid rgba(51, 65, 85, 0.6)',
                      borderRadius: '8px',
                      padding: '12px',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontSize: '13px', fontWeight: 800, color: '#f8fafc' }}>
                        {node.camera_id} • {node.camera_name}
                      </span>
                      <span className={`badge ${node.observation_type === 'OBSERVED' ? 'badge-cyan' : 'badge-amber'}`}>
                        {node.observation_type}
                      </span>
                    </div>

                    <div style={{ fontSize: '11px', color: '#94a3b8', marginTop: '4px' }}>
                      {node.location_name}
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '8px', fontSize: '11px' }}>
                      <span style={{ color: '#64748b' }}>
                        {new Date(node.timestamp).toLocaleTimeString()} UTC
                      </span>
                      {node.ocr_confidence && (
                        <span style={{ color: '#34d399', fontWeight: 600 }}>
                          OCR Conf: {(node.ocr_confidence * 100).toFixed(0)}%
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* GIS Map Visualization */}
        <div className="glass-panel" style={{ overflow: 'hidden' }}>
          <GISMap cameras={cameras} trajectory={trajectory} />
        </div>
      </div>
    </div>
  );
};
