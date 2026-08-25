import React from 'react';
import type { MacroAnalytics } from '../types';
import { Bar, Doughnut } from 'react-chartjs-2';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend,
  ArcElement,
} from 'chart.js';
import { BarChart3, TrendingUp, Compass, Activity } from 'lucide-react';

ChartJS.register(CategoryScale, LinearScale, BarElement, Title, Tooltip, Legend, ArcElement);

interface AnalyticsPageProps {
  analytics: MacroAnalytics | null;
}

export const AnalyticsPage: React.FC<AnalyticsPageProps> = ({ analytics }) => {
  // Chart 1: 24-Hour Traffic Volume
  const hourlyData = {
    labels: analytics?.hourly_trends.map((h) => h.hour) ?? [],
    datasets: [
      {
        label: 'Vehicles Detected',
        data: analytics?.hourly_trends.map((h) => h.count) ?? [],
        backgroundColor: 'rgba(56, 189, 248, 0.65)',
        borderColor: '#38bdf8',
        borderWidth: 1,
        borderRadius: 4,
      },
    ],
  };

  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
    },
    scales: {
      x: {
        grid: { color: 'rgba(51, 65, 85, 0.2)' },
        ticks: { color: '#94a3b8', font: { size: 10 } },
      },
      y: {
        grid: { color: 'rgba(51, 65, 85, 0.2)' },
        ticks: { color: '#94a3b8', font: { size: 10 } },
      },
    },
  };

  // Chart 2: Vehicle Composition Donut
  const compData = {
    labels: analytics?.vehicle_composition.map((c) => c.vehicle_type) ?? ['CAR', 'MOTORCYCLE', 'BUS', 'TRUCK'],
    datasets: [
      {
        data: analytics?.vehicle_composition.map((c) => c.count) ?? [40, 30, 15, 15],
        backgroundColor: ['#38bdf8', '#10b981', '#f59e0b', '#a855f7'],
        borderColor: '#0f172a',
        borderWidth: 2,
      },
    ],
  };

  return (
    <div style={{ padding: '0 16px 16px 16px', display: 'flex', flexDirection: 'column', gap: '14px', flex: 1 }}>
      {/* 1. Header Metrics */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px' }}>
        <div className="glass-panel" style={{ padding: '14px 16px' }}>
          <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: 600 }}>Total City Flow</div>
          <div style={{ fontSize: '22px', fontWeight: 800, color: '#f8fafc', marginTop: '4px' }}>
            {analytics?.total_detections_today ?? 77} <span style={{ fontSize: '12px', color: '#94a3b8' }}>Detections</span>
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '14px 16px' }}>
          <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: 600 }}>Unique Fleet Count</div>
          <div style={{ fontSize: '22px', fontWeight: 800, color: '#38bdf8', marginTop: '4px' }}>
            {analytics?.unique_vehicles_today ?? 50} <span style={{ fontSize: '12px', color: '#94a3b8' }}>Plates</span>
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '14px 16px' }}>
          <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: 600 }}>Active Corridors</div>
          <div style={{ fontSize: '22px', fontWeight: 800, color: '#10b981', marginTop: '4px' }}>
            4 / 4 <span style={{ fontSize: '12px', color: '#94a3b8' }}>Monitored</span>
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '14px 16px' }}>
          <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: 600 }}>Avg Corridor TTR</div>
          <div style={{ fontSize: '22px', fontWeight: 800, color: '#34d399', marginTop: '4px' }}>
            1.08 <span style={{ fontSize: '12px', color: '#94a3b8' }}>Free Flow</span>
          </div>
        </div>
      </div>

      {/* 2. Charts Row: Hourly Volume & Vehicle Classification */}
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: '14px' }}>
        <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <TrendingUp size={18} color="#38bdf8" />
            <span style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>Hourly Traffic Volume Trend (24h)</span>
          </div>
          <div style={{ height: '220px' }}>
            <Bar data={hourlyData} options={chartOptions} />
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <Activity size={18} color="#10b981" />
            <span style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>Fleet Vehicle Composition</span>
          </div>
          <div style={{ height: '220px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <Doughnut data={compData} options={{ maintainAspectRatio: false, plugins: { legend: { position: 'bottom', labels: { color: '#94a3b8', font: { size: 10 } } } } }} />
          </div>
        </div>
      </div>

      {/* 3. Route Usage & Origin-Destination Matrix */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '14px' }}>
        {/* Route Segment Usage */}
        <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <Compass size={18} color="#06b6d4" />
            <span style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>Corridor Route Segment Usage</span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', overflowY: 'auto', maxHeight: '220px' }}>
            {analytics?.route_usages.map((r, idx) => (
              <div key={idx} style={{ background: 'rgba(30, 41, 59, 0.5)', padding: '10px 14px', borderRadius: '8px', border: '1px solid rgba(51, 65, 85, 0.5)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <div style={{ fontSize: '13px', fontWeight: 700, color: '#f8fafc' }}>
                    {r.from_name} → {r.to_name}
                  </div>
                  <div style={{ fontSize: '11px', color: '#94a3b8', marginTop: '2px' }}>
                    {r.from_camera} to {r.to_camera}
                  </div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: '14px', fontWeight: 800, color: '#38bdf8' }}>{r.count} Trips</div>
                  {r.avg_speed_kmh && (
                    <div style={{ fontSize: '11px', color: '#34d399' }}>{r.avg_speed_kmh} km/h avg</div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Origin-Destination (OD) Matrix Table */}
        <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <BarChart3 size={18} color="#f59e0b" />
            <span style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc' }}>Origin-Destination (OD) Matrix</span>
          </div>
          <div style={{ overflowY: 'auto', maxHeight: '220px' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px', textAlign: 'left' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid rgba(51, 65, 85, 0.6)', color: '#94a3b8' }}>
                  <th style={{ padding: '8px' }}>Origin</th>
                  <th style={{ padding: '8px' }}>Destination</th>
                  <th style={{ padding: '8px', textAlign: 'right' }}>Trip Volume</th>
                </tr>
              </thead>
              <tbody>
                {analytics?.od_matrix.map((cell, idx) => (
                  <tr key={idx} style={{ borderBottom: '1px solid rgba(51, 65, 85, 0.3)' }}>
                    <td style={{ padding: '8px', fontWeight: 600, color: '#f8fafc' }}>{cell.origin_name}</td>
                    <td style={{ padding: '8px', fontWeight: 600, color: '#f8fafc' }}>{cell.destination_name}</td>
                    <td style={{ padding: '8px', textAlign: 'right', fontWeight: 800, color: '#38bdf8' }}>{cell.trip_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* 4. Corridor Congestion Table */}
      <div className="glass-panel" style={{ padding: '16px' }}>
        <div style={{ fontSize: '14px', fontWeight: 700, color: '#f8fafc', marginBottom: '12px' }}>
          Corridor Congestion Index (Travel Time Ratio = Observed / Free-Flow)
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px' }}>
          {analytics?.congestion_indicators.map((c, idx) => (
            <div key={idx} style={{ background: 'rgba(30, 41, 59, 0.5)', padding: '12px', borderRadius: '8px', border: '1px solid rgba(51, 65, 85, 0.5)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '12px', fontWeight: 700, color: '#f8fafc' }}>{c.corridor}</span>
                <span className={`badge ${c.congestion_level === 'LOW' ? 'badge-emerald' : 'badge-amber'}`}>
                  {c.congestion_level}
                </span>
              </div>
              <div style={{ fontSize: '11px', color: '#94a3b8', marginTop: '4px' }}>{c.road_name}</div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '10px', fontSize: '12px' }}>
                <span style={{ color: '#94a3b8' }}>TTR: <strong>{c.travel_time_ratio}x</strong></span>
                <span style={{ color: '#38bdf8' }}>{c.observed_time_min} min</span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
