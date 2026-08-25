import React, { useState } from 'react';
import type { BlacklistEntry, AlertEntry } from '../types';
import { api } from '../services/api';
import { AlertOctagon, Plus, Trash2, ShieldAlert } from 'lucide-react';

interface BlacklistPageProps {
  blacklist: BlacklistEntry[];
  alerts: AlertEntry[];
  onRefresh: () => void;
}

export const BlacklistPage: React.FC<BlacklistPageProps> = ({ blacklist, alerts, onRefresh }) => {
  const [newPlate, setNewPlate] = useState<string>('');
  const [newReason, setNewReason] = useState<string>('');
  const [newSeverity, setNewSeverity] = useState<string>('HIGH');
  const [newNotes, setNewNotes] = useState<string>('');
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newPlate || !newReason) return;

    setIsSubmitting(true);
    try {
      await api.addToBlacklist({
        plate_number: newPlate.trim().toUpperCase(),
        reason: newReason.trim(),
        severity: newSeverity,
        notes: newNotes.trim(),
      });
      setNewPlate('');
      setNewReason('');
      setNewNotes('');
      onRefresh();
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDelete = async (id: string) => {
    await api.deleteBlacklist(id);
    onRefresh();
  };

  const handleUpdateAlertStatus = async (alertId: string, newStatus: string) => {
    await api.updateAlert(alertId, newStatus);
    onRefresh();
  };

  return (
    <div style={{ padding: '0 16px 16px 16px', display: 'flex', flexDirection: 'column', gap: '14px', flex: 1 }}>
      {/* 1. Add Blacklist Form */}
      <div className="glass-panel" style={{ padding: '16px 20px' }}>
        <div style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc', display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
          <Plus size={16} color="#38bdf8" />
          <span>Flag New Vehicle to Blacklist Registry</span>
        </div>

        <form onSubmit={handleAdd} style={{ display: 'grid', gridTemplateColumns: '1.5fr 2fr 1fr 1fr auto', gap: '12px', alignItems: 'flex-end' }}>
          <div>
            <label style={{ display: 'block', fontSize: '11px', color: '#94a3b8', marginBottom: '4px' }}>Plate Number</label>
            <input
              type="text"
              value={newPlate}
              onChange={(e) => setNewPlate(e.target.value)}
              placeholder="e.g. TN47AB9999"
              style={{ width: '100%', background: 'rgba(15, 23, 42, 0.8)', border: '1px solid rgba(51, 65, 85, 0.8)', borderRadius: '6px', padding: '8px 10px', color: '#f8fafc', fontFamily: 'monospace', fontWeight: 700, outline: 'none' }}
              required
            />
          </div>

          <div>
            <label style={{ display: 'block', fontSize: '11px', color: '#94a3b8', marginBottom: '4px' }}>Reason / Alert Description</label>
            <input
              type="text"
              value={newReason}
              onChange={(e) => setNewReason(e.target.value)}
              placeholder="e.g. Stolen Vehicle / FIR #204"
              style={{ width: '100%', background: 'rgba(15, 23, 42, 0.8)', border: '1px solid rgba(51, 65, 85, 0.8)', borderRadius: '6px', padding: '8px 10px', color: '#f8fafc', outline: 'none' }}
              required
            />
          </div>

          <div>
            <label style={{ display: 'block', fontSize: '11px', color: '#94a3b8', marginBottom: '4px' }}>Severity</label>
            <select
              value={newSeverity}
              onChange={(e) => setNewSeverity(e.target.value)}
              style={{ width: '100%', background: 'rgba(15, 23, 42, 0.8)', border: '1px solid rgba(51, 65, 85, 0.8)', borderRadius: '6px', padding: '8px 10px', color: '#f8fafc', outline: 'none' }}
            >
              <option value="LOW">LOW</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="HIGH">HIGH</option>
              <option value="CRITICAL">CRITICAL</option>
            </select>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: '11px', color: '#94a3b8', marginBottom: '4px' }}>Notes</label>
            <input
              type="text"
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              placeholder="Optional remarks"
              style={{ width: '100%', background: 'rgba(15, 23, 42, 0.8)', border: '1px solid rgba(51, 65, 85, 0.8)', borderRadius: '6px', padding: '8px 10px', color: '#f8fafc', outline: 'none' }}
            />
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            style={{
              background: 'linear-gradient(135deg, #ef4444, #dc2626)',
              color: '#ffffff',
              border: 'none',
              borderRadius: '6px',
              padding: '9px 18px',
              fontSize: '12px',
              fontWeight: 700,
              cursor: 'pointer',
              boxShadow: '0 4px 12px rgba(239, 68, 68, 0.3)',
            }}
          >
            {isSubmitting ? 'Flagging...' : 'Add Flag'}
          </button>
        </form>
      </div>

      {/* 2. Side-by-Side: Blacklist Registry Table & Real-Time Alert Log */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.2fr', gap: '14px', flex: 1 }}>
        {/* Blacklist Table */}
        <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <ShieldAlert size={18} color="#ef4444" />
            <span style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>Active Blacklist Registry</span>
          </div>

          <div style={{ overflowY: 'auto', flex: 1 }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px', textAlign: 'left' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid rgba(51, 65, 85, 0.6)', color: '#94a3b8' }}>
                  <th style={{ padding: '8px' }}>Plate</th>
                  <th style={{ padding: '8px' }}>Reason</th>
                  <th style={{ padding: '8px' }}>Severity</th>
                  <th style={{ padding: '8px', textAlign: 'right' }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {blacklist.map((item) => (
                  <tr key={item.blacklist_id} style={{ borderBottom: '1px solid rgba(51, 65, 85, 0.3)' }}>
                    <td style={{ padding: '8px', fontFamily: 'monospace', fontWeight: 800, color: '#38bdf8' }}>
                      {item.plate_number}
                    </td>
                    <td style={{ padding: '8px', color: '#cbd5e1' }}>{item.reason}</td>
                    <td style={{ padding: '8px' }}>
                      <span className={`badge ${item.severity === 'CRITICAL' ? 'badge-rose' : item.severity === 'HIGH' ? 'badge-amber' : 'badge-cyan'}`}>
                        {item.severity}
                      </span>
                    </td>
                    <td style={{ padding: '8px', textAlign: 'right' }}>
                      <button
                        onClick={() => handleDelete(item.blacklist_id)}
                        style={{ background: 'transparent', border: 'none', color: '#f87171', cursor: 'pointer' }}
                        title="Remove from blacklist"
                      >
                        <Trash2 size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Real-Time Alert Log */}
        <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <AlertOctagon size={18} color="#f59e0b" />
            <span style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>Real-Time Triggered Alert Events</span>
          </div>

          <div style={{ overflowY: 'auto', flex: 1, display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {alerts.length === 0 ? (
              <div style={{ textAlign: 'center', color: '#64748b', fontSize: '12px', marginTop: '40px' }}>
                No active alert events.
              </div>
            ) : (
              alerts.map((al) => (
                <div
                  key={al.alert_id}
                  style={{
                    background: 'rgba(30, 41, 59, 0.5)',
                    border: '1px solid rgba(239, 68, 68, 0.4)',
                    borderRadius: '8px',
                    padding: '12px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '6px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span style={{ fontFamily: 'monospace', fontWeight: 900, fontSize: '14px', color: '#f43f5e' }}>
                        {al.plate_number}
                      </span>
                      <span className="badge badge-rose">{al.alert_type}</span>
                    </div>
                    <span className="badge badge-amber">{al.status}</span>
                  </div>

                  <div style={{ fontSize: '12px', color: '#cbd5e1' }}>{al.details}</div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '11px', color: '#94a3b8', marginTop: '4px' }}>
                    <span>{al.camera_name || al.camera_id} • {new Date(al.timestamp).toLocaleTimeString()} UTC</span>
                    <div style={{ display: 'flex', gap: '6px' }}>
                      {al.status === 'NEW' && (
                        <button
                          onClick={() => handleUpdateAlertStatus(al.alert_id, 'ACKNOWLEDGED')}
                          style={{ background: 'rgba(56, 189, 248, 0.2)', border: '1px solid #38bdf8', color: '#38bdf8', padding: '2px 8px', borderRadius: '4px', fontSize: '10px', cursor: 'pointer' }}
                        >
                          Acknowledge
                        </button>
                      )}
                      {al.status !== 'RESOLVED' && (
                        <button
                          onClick={() => handleUpdateAlertStatus(al.alert_id, 'RESOLVED')}
                          style={{ background: 'rgba(16, 185, 129, 0.2)', border: '1px solid #10b981', color: '#34d399', padding: '2px 8px', borderRadius: '4px', fontSize: '10px', cursor: 'pointer' }}
                        >
                          Resolve
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
