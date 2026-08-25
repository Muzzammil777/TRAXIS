import React from 'react';
import { LayoutDashboard, Navigation, BarChart3, AlertOctagon, Video } from 'lucide-react';

interface SidebarProps {
  currentTab: string;
  onSelectTab: (tab: string) => void;
  alertCount: number;
}

export const Sidebar: React.FC<SidebarProps> = ({ currentTab, onSelectTab, alertCount }) => {
  const navItems = [
    { id: 'dashboard', label: 'Command Center', icon: LayoutDashboard },
    { id: 'tracking', label: 'Vehicle Tracking', icon: Navigation },
    { id: 'analytics', label: 'Traffic Analytics', icon: BarChart3 },
    { id: 'blacklist', label: 'Blacklist & Alerts', icon: AlertOctagon, badge: alertCount },
    { id: 'cameras', label: 'Camera Manager', icon: Video },
  ];

  return (
    <aside
      className="glass-panel"
      style={{
        width: '230px',
        margin: '12px 0 12px 16px',
        padding: '16px 10px',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        height: 'calc(100vh - 24px)',
      }}
    >
      <div>
        {/* Navigation Links */}
        <nav style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = currentTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelectTab(item.id)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '10px 14px',
                  borderRadius: '8px',
                  border: isActive ? '1px solid rgba(56, 189, 248, 0.4)' : '1px solid transparent',
                  background: isActive
                    ? 'linear-gradient(90deg, rgba(6, 182, 212, 0.2), rgba(59, 130, 246, 0.1))'
                    : 'transparent',
                  color: isActive ? '#38bdf8' : '#94a3b8',
                  fontSize: '13px',
                  fontWeight: isActive ? 700 : 500,
                  cursor: 'pointer',
                  transition: 'all 0.2s ease',
                  textAlign: 'left',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <Icon size={18} color={isActive ? '#38bdf8' : '#94a3b8'} />
                  <span>{item.label}</span>
                </div>
                {item.badge !== undefined && item.badge > 0 && (
                  <span
                    style={{
                      background: '#ef4444',
                      color: '#ffffff',
                      fontSize: '10px',
                      fontWeight: 700,
                      padding: '2px 6px',
                      borderRadius: '9999px',
                      boxShadow: '0 0 6px rgba(239, 68, 68, 0.6)',
                    }}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Network Node Info Card */}
      <div
        style={{
          background: 'rgba(30, 41, 59, 0.5)',
          padding: '12px',
          borderRadius: '8px',
          border: '1px solid rgba(51, 65, 85, 0.5)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px' }}>
          <div style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#10b981' }} />
          <span style={{ fontSize: '11px', fontWeight: 600, color: '#e2e8f0' }}>Karur Grid (4 Nodes)</span>
        </div>
        <div style={{ fontSize: '10px', color: '#94a3b8', lineHeight: '1.4' }}>
          CAM_A, CAM_B, CAM_C, CAM_D connected via Road Graph.
        </div>
      </div>
    </aside>
  );
};
