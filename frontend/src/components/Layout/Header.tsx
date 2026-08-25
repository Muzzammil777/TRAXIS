import React, { useState, useEffect } from 'react';
import { Shield, Bell, Play, Radio, RefreshCw } from 'lucide-react';

interface HeaderProps {
  onTriggerDemo: () => void;
  activeAlertCount: number;
}

export const Header: React.FC<HeaderProps> = ({ onTriggerDemo, activeAlertCount }) => {
  const [timeStr, setTimeStr] = useState<string>('');
  const [isSimulating, setIsSimulating] = useState<boolean>(false);

  useEffect(() => {
    const updateTime = () => {
      const now = new Date();
      setTimeStr(now.toLocaleTimeString('en-US', { hour12: false }));
    };
    updateTime();
    const interval = setInterval(updateTime, 1000);
    return () => clearInterval(interval);
  }, []);

  const handleSimulate = async () => {
    setIsSimulating(true);
    try {
      await onTriggerDemo();
    } finally {
      setTimeout(() => setIsSimulating(false), 1200);
    }
  };

  return (
    <header className="glass-panel" style={{ margin: '12px 16px 8px 16px', padding: '12px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', zIndex: 1000 }}>
      {/* Title & Brand */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
        <div style={{ background: 'linear-gradient(135deg, #06b6d4, #3b82f6)', padding: '8px', borderRadius: '8px', display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: '0 0 15px rgba(6, 182, 212, 0.4)' }}>
          <Shield size={22} color="#ffffff" />
        </div>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <h1 style={{ fontSize: '18px', fontWeight: 800, letterSpacing: '1px', color: '#f8fafc' }}>
              TRAXIS
            </h1>
            <span className="badge badge-cyan">BEL Urban ANPR</span>
          </div>
          <p style={{ fontSize: '11px', color: '#94a3b8', marginTop: '1px' }}>
            City-Wide Multi-Camera ANPR Trajectory Tracking & Traffic Analytics
          </p>
        </div>
      </div>

      {/* Center Live Status */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', background: 'rgba(16, 185, 129, 0.1)', padding: '6px 12px', borderRadius: '6px', border: '1px solid rgba(16, 185, 129, 0.3)' }}>
          <Radio size={14} className="radar-ping" color="#10b981" />
          <span style={{ fontSize: '12px', fontWeight: 600, color: '#34d399' }}>AI ENGINE ACTIVE</span>
        </div>

        <div style={{ fontFamily: 'monospace', fontSize: '14px', color: '#e2e8f0', background: 'rgba(30, 41, 59, 0.6)', padding: '6px 14px', borderRadius: '6px', border: '1px solid rgba(51, 65, 85, 0.6)' }}>
          {timeStr || '12:00:00'} UTC
        </div>
      </div>

      {/* Action Controls */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
        {/* Scenario Demo Button */}
        <button
          onClick={handleSimulate}
          disabled={isSimulating}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            background: 'linear-gradient(135deg, #2563eb, #1d4ed8)',
            color: '#ffffff',
            border: 'none',
            padding: '8px 16px',
            borderRadius: '8px',
            fontSize: '12px',
            fontWeight: 600,
            cursor: 'pointer',
            boxShadow: '0 4px 12px rgba(37, 99, 235, 0.35)',
            transition: 'all 0.2s ease',
          }}
        >
          {isSimulating ? <RefreshCw size={14} className="animate-spin" /> : <Play size={14} />}
          <span>BEL Demo (A → B → D)</span>
        </button>

        {/* Alert Bell Badge */}
        <div style={{ position: 'relative', background: 'rgba(30, 41, 59, 0.8)', padding: '8px', borderRadius: '8px', border: '1px solid rgba(51, 65, 85, 0.8)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Bell size={18} color={activeAlertCount > 0 ? '#f43f5e' : '#94a3b8'} />
          {activeAlertCount > 0 && (
            <span
              style={{
                position: 'absolute',
                top: '-4px',
                right: '-4px',
                background: '#ef4444',
                color: '#fff',
                borderRadius: '50%',
                width: '18px',
                height: '18px',
                fontSize: '10px',
                fontWeight: 700,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                boxShadow: '0 0 8px rgba(239, 68, 68, 0.8)',
              }}
            >
              {activeAlertCount}
            </span>
          )}
        </div>
      </div>
    </header>
  );
};
