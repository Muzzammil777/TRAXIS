import React, { useState } from 'react';
import type { Camera } from '../types';
import { api } from '../services/api';
import { Video, Settings, Wifi, CheckCircle2, AlertCircle, RefreshCw } from 'lucide-react';

interface CamerasPageProps {
  cameras: Camera[];
  onRefresh: () => void;
}

export const CamerasPage: React.FC<CamerasPageProps> = ({ cameras, onRefresh }) => {
  const [testingCamId, setTestingCamId] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<Record<string, any>>({});
  const [editingCam, setEditingCam] = useState<Camera | null>(null);
  const [streamUrl, setStreamUrl] = useState<string>('');
  const [streamType, setStreamType] = useState<string>('SMARTPHONE_IP');

  const handleStartEdit = (cam: Camera) => {
    setEditingCam(cam);
    setStreamUrl(cam.stream_url);
    setStreamType(cam.stream_type);
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingCam) return;

    let cleanUrl = streamUrl.trim();
    if (streamType === 'SMARTPHONE_IP' && cleanUrl.startsWith('http://')) {
      if (cleanUrl.includes(':8080') && !cleanUrl.endsWith('/video') && !cleanUrl.endsWith('/shot.jpg') && !cleanUrl.endsWith('.mjpeg')) {
        cleanUrl = cleanUrl.replace(/\/+$/, '') + '/video';
      }
    }

    const targetCamId = editingCam.camera_id;
    await api.updateCamera(targetCamId, {
      stream_url: cleanUrl,
      stream_type: streamType,
      status: 'ACTIVE',
    });
    setEditingCam(null);
    onRefresh();
    handleTestConnection(targetCamId);
  };

  const handleTestConnection = async (cameraId: string) => {
    setTestingCamId(cameraId);
    try {
      const res = await api.testCamera(cameraId);
      setTestResult((prev) => ({ ...prev, [cameraId]: res }));
    } catch (e: any) {
      setTestResult((prev) => ({
        ...prev,
        [cameraId]: { connected: false, error: 'Connection failed' },
      }));
    } finally {
      setTestingCamId(null);
    }
  };

  return (
    <div style={{ padding: '0 16px 16px 16px', display: 'flex', flexDirection: 'column', gap: '14px', flex: 1 }}>
      {/* Page Title */}
      <div className="glass-panel" style={{ padding: '16px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h2 style={{ fontSize: '16px', fontWeight: 800, color: '#f8fafc' }}>
            Camera Ingestion & Network Node Manager
          </h2>
          <p style={{ fontSize: '11px', color: '#94a3b8', marginTop: '2px' }}>
            Configure Smartphone IP streams (IP Webcam app), recorded MP4 videos, RTSP CCTV, or USB webcams.
          </p>
        </div>
        <button
          onClick={onRefresh}
          style={{
            background: 'rgba(30, 41, 59, 0.8)',
            border: '1px solid rgba(51, 65, 85, 0.8)',
            color: '#cbd5e1',
            padding: '8px 14px',
            borderRadius: '6px',
            fontSize: '12px',
            display: 'flex',
            alignItems: 'center',
            gap: '6px',
            cursor: 'pointer',
          }}
        >
          <RefreshCw size={14} />
          <span>Refresh Feeds</span>
        </button>
      </div>

      {/* 4 Camera Cards Grid */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '14px' }}>
        {cameras.map((cam) => {
          const test = testResult[cam.camera_id];
          return (
            <div key={cam.camera_id} className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <div style={{ background: 'rgba(6, 182, 212, 0.15)', padding: '8px', borderRadius: '8px', color: '#06b6d4' }}>
                    <Video size={20} />
                  </div>
                  <div>
                    <div style={{ fontSize: '14px', fontWeight: 800, color: '#f8fafc' }}>
                      {cam.camera_id} • {cam.camera_name}
                    </div>
                    <div style={{ fontSize: '11px', color: '#94a3b8' }}>{cam.location_name}</div>
                  </div>
                </div>

                <span className={`badge ${cam.status === 'ACTIVE' ? 'badge-emerald' : 'badge-rose'}`}>
                  {cam.status}
                </span>
              </div>

              {/* Coordinates & Stream Info */}
              <div style={{ background: 'rgba(15, 23, 42, 0.6)', padding: '10px 12px', borderRadius: '8px', border: '1px solid rgba(51, 65, 85, 0.4)', fontSize: '12px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#94a3b8' }}>Stream Source:</span>
                  <span style={{ color: '#38bdf8', fontFamily: 'monospace', fontWeight: 600 }}>{cam.stream_type}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#94a3b8' }}>Source URL:</span>
                  <span style={{ color: '#e2e8f0', fontFamily: 'monospace', maxWidth: '240px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {cam.stream_url}
                  </span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#94a3b8' }}>GPS Location:</span>
                  <span style={{ color: '#94a3b8', fontFamily: 'monospace' }}>
                    {cam.latitude.toFixed(4)}°N, {cam.longitude.toFixed(4)}°E
                  </span>
                </div>
              </div>

              {/* Action Buttons */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '4px' }}>
                <button
                  onClick={() => handleTestConnection(cam.camera_id)}
                  disabled={testingCamId === cam.camera_id}
                  style={{
                    background: 'rgba(30, 41, 59, 0.8)',
                    border: '1px solid rgba(56, 189, 248, 0.3)',
                    color: '#38bdf8',
                    padding: '6px 12px',
                    borderRadius: '6px',
                    fontSize: '11px',
                    fontWeight: 600,
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                  }}
                >
                  <Wifi size={12} />
                  <span>{testingCamId === cam.camera_id ? 'Pinging...' : 'Test Stream Ping'}</span>
                </button>

                <button
                  onClick={() => handleStartEdit(cam)}
                  style={{
                    background: 'rgba(51, 65, 85, 0.5)',
                    border: '1px solid rgba(71, 85, 105, 0.6)',
                    color: '#e2e8f0',
                    padding: '6px 12px',
                    borderRadius: '6px',
                    fontSize: '11px',
                    fontWeight: 600,
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                  }}
                >
                  <Settings size={12} />
                  <span>Configure Source</span>
                </button>
              </div>

              {/* Ping Result Alert */}
              {test && (
                <div
                  style={{
                    background: test.connected ? 'rgba(16, 185, 129, 0.1)' : 'rgba(239, 68, 68, 0.1)',
                    border: `1px solid ${test.connected ? 'rgba(16, 185, 129, 0.4)' : 'rgba(239, 68, 68, 0.4)'}`,
                    borderRadius: '6px',
                    padding: '6px 10px',
                    fontSize: '11px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    color: test.connected ? '#34d399' : '#f87171',
                  }}
                >
                  {test.connected ? <CheckCircle2 size={12} /> : <AlertCircle size={12} />}
                  <span>
                    {test.connected ? `Connected Successfully (${test.fps} FPS)` : `Connection Error: ${test.error || 'No frame received'}`}
                  </span>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Edit Modal / Drawer */}
      {editingCam && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)', backdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 2000 }}>
          <div className="glass-panel" style={{ width: '460px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <h3 style={{ fontSize: '15px', fontWeight: 800, color: '#f8fafc' }}>
              Configure Stream: {editingCam.camera_id} ({editingCam.camera_name})
            </h3>

            <form onSubmit={handleSaveEdit} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div>
                <label style={{ display: 'block', fontSize: '11px', color: '#94a3b8', marginBottom: '4px' }}>Stream Type</label>
                <select
                  value={streamType}
                  onChange={(e) => setStreamType(e.target.value)}
                  style={{ width: '100%', background: 'rgba(15, 23, 42, 0.9)', border: '1px solid rgba(51, 65, 85, 0.8)', borderRadius: '6px', padding: '8px', color: '#f8fafc', outline: 'none' }}
                >
                  <option value="SMARTPHONE_IP">Smartphone IP Stream (IP Webcam app)</option>
                  <option value="VIDEO_FILE">Recorded Video File (MP4/AVI loop)</option>
                  <option value="RTSP">RTSP Camera Feed</option>
                  <option value="WEBCAM">USB / Integrated Webcam</option>
                </select>
              </div>

              <div>
                <label style={{ display: 'block', fontSize: '11px', color: '#94a3b8', marginBottom: '4px' }}>Stream URL or Device Index</label>
                <input
                  type="text"
                  value={streamUrl}
                  onChange={(e) => setStreamUrl(e.target.value)}
                  placeholder="e.g. http://192.168.1.100:8080/video or 0"
                  style={{ width: '100%', background: 'rgba(15, 23, 42, 0.9)', border: '1px solid rgba(51, 65, 85, 0.8)', borderRadius: '6px', padding: '8px', color: '#f8fafc', fontFamily: 'monospace', outline: 'none' }}
                  required
                />
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginTop: '6px' }}>
                <button
                  type="button"
                  onClick={() => setEditingCam(null)}
                  style={{ background: 'transparent', border: '1px solid rgba(51, 65, 85, 0.8)', color: '#94a3b8', padding: '6px 14px', borderRadius: '6px', fontSize: '12px', cursor: 'pointer' }}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  style={{ background: 'linear-gradient(135deg, #06b6d4, #3b82f6)', color: '#ffffff', border: 'none', padding: '6px 16px', borderRadius: '6px', fontSize: '12px', fontWeight: 700, cursor: 'pointer' }}
                >
                  Save Configuration
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
