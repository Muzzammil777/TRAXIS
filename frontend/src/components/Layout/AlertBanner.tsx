import React from 'react';
import type { AlertEntry } from '../../types';
import { ShieldAlert, X } from 'lucide-react';

interface AlertBannerProps {
  alert: AlertEntry | null;
  onDismiss: () => void;
  onViewPlate: (plate: string) => void;
}

export const AlertBanner: React.FC<AlertBannerProps> = ({ alert, onDismiss, onViewPlate }) => {
  if (!alert) return null;

  return (
    <div
      style={{
        position: 'fixed',
        top: '20px',
        right: '20px',
        width: '380px',
        background: 'rgba(15, 23, 42, 0.95)',
        border: '2px solid #ef4444',
        borderRadius: '12px',
        padding: '16px',
        boxShadow: '0 0 30px rgba(239, 68, 68, 0.4)',
        backdropFilter: 'blur(16px)',
        zIndex: 9999,
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
        animation: 'alert-flash 2s infinite ease-in-out',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <ShieldAlert size={20} color="#ef4444" />
          <span style={{ fontSize: '13px', fontWeight: 800, color: '#f43f5e', letterSpacing: '0.5px' }}>
            CRITICAL BLACKLIST ALERT
          </span>
        </div>
        <button onClick={onDismiss} style={{ background: 'transparent', border: 'none', color: '#94a3b8', cursor: 'pointer' }}>
          <X size={16} />
        </button>
      </div>

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: 'rgba(239, 68, 68, 0.15)', padding: '8px 12px', borderRadius: '8px' }}>
        <span style={{ fontFamily: 'monospace', fontWeight: 900, fontSize: '16px', color: '#f8fafc' }}>
          {alert.plate_number}
        </span>
        <span className="badge badge-rose">{(alert.confidence * 100).toFixed(0)}% CONFIDENCE</span>
      </div>

      <div style={{ fontSize: '12px', color: '#cbd5e1' }}>
        {alert.details || 'Vehicle flagged in active criminal / stolen database.'}
      </div>

      <div style={{ fontSize: '11px', color: '#94a3b8', display: 'flex', justifyContent: 'space-between' }}>
        <span>Camera: {alert.camera_name || alert.camera_id}</span>
        <span>{new Date(alert.timestamp).toLocaleTimeString()} UTC</span>
      </div>

      <div style={{ display: 'flex', gap: '8px', marginTop: '4px' }}>
        <button
          onClick={() => {
            onViewPlate(alert.plate_number);
            onDismiss();
          }}
          style={{
            flex: 1,
            background: 'linear-gradient(135deg, #ef4444, #dc2626)',
            color: '#ffffff',
            border: 'none',
            borderRadius: '6px',
            padding: '8px',
            fontSize: '12px',
            fontWeight: 700,
            cursor: 'pointer',
          }}
        >
          Track Trajectory
        </button>
        <button
          onClick={onDismiss}
          style={{
            background: 'rgba(51, 65, 85, 0.6)',
            border: '1px solid rgba(71, 85, 105, 0.6)',
            color: '#cbd5e1',
            borderRadius: '6px',
            padding: '8px 14px',
            fontSize: '12px',
            cursor: 'pointer',
          }}
        >
          Dismiss
        </button>
      </div>
    </div>
  );
};
