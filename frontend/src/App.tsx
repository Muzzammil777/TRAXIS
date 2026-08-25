import React, { useState, useEffect } from 'react';
import type { Camera, Detection, AlertEntry, BlacklistEntry, MacroAnalytics } from './types';
import { api } from './services/api';
import { detectionsSocket, alertsSocket } from './services/websocket';

import { Header } from './components/Layout/Header';
import { Sidebar } from './components/Layout/Sidebar';
import { AlertBanner } from './components/Layout/AlertBanner';

import { DashboardPage } from './pages/DashboardPage';
import { TrackingPage } from './pages/TrackingPage';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { BlacklistPage } from './pages/BlacklistPage';
import { CamerasPage } from './pages/CamerasPage';

export const App: React.FC = () => {
  const [currentTab, setCurrentTab] = useState<string>('dashboard');
  const [selectedPlate, setSelectedPlate] = useState<string>('TN38AB1234');

  // Application Data States
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [recentDetections, setRecentDetections] = useState<Detection[]>([]);
  const [alerts, setAlerts] = useState<AlertEntry[]>([]);
  const [blacklist, setBlacklist] = useState<BlacklistEntry[]>([]);
  const [analytics, setAnalytics] = useState<MacroAnalytics | null>(null);

  // Active Popup Alert
  const [popupAlert, setPopupAlert] = useState<AlertEntry | null>(null);

  // 1. Initial Data Fetching
  const refreshData = async () => {
    try {
      const [cams, dets, alts, bls, anl] = await Promise.all([
        api.getCameras(),
        api.getDetections(undefined, undefined, 40),
        api.getAlerts(undefined, 30),
        api.getBlacklist(),
        api.getMacroAnalytics(),
      ]);
      setCameras(cams);
      setRecentDetections(dets);
      setAlerts(alts);
      setBlacklist(bls);
      setAnalytics(anl);
    } catch (err) {
      console.error('Error fetching initial TRAXIS data:', err);
    }
  };

  useEffect(() => {
    refreshData();
    const interval = setInterval(refreshData, 15000); // 15s polling fallback
    return () => clearInterval(interval);
  }, []);

  // 2. Real-Time WebSockets Subscription
  useEffect(() => {
    const unsubDetections = detectionsSocket.subscribe((msg) => {
      if (msg.type === 'NEW_DETECTION' && msg.data) {
        setRecentDetections((prev) => [msg.data, ...prev.slice(0, 49)]);
      }
    });

    const unsubAlerts = alertsSocket.subscribe((msg) => {
      if (msg.type === 'NEW_ALERT' && msg.data) {
        setAlerts((prev) => [msg.data, ...prev]);
        setPopupAlert(msg.data);
      }
    });

    return () => {
      unsubDetections();
      unsubAlerts();
    };
  }, []);

  // 3. Demo Simulation Trigger (BEL 4-Camera Scenario A -> B -> D)
  const handleTriggerDemo = async () => {
    await api.simulateDemoTrip('TN38AB1234', 'CAR', true);
    setSelectedPlate('TN38AB1234');
    await refreshData();
  };

  const handleSelectPlateToTrack = (plate: string) => {
    setSelectedPlate(plate);
    setCurrentTab('tracking');
  };

  const activeAlertCount = alerts.filter((a) => a.status === 'NEW').length;

  return (
    <div className="app-container">
      {/* Sidebar Navigation */}
      <Sidebar
        currentTab={currentTab}
        onSelectTab={setCurrentTab}
        alertCount={activeAlertCount}
      />

      {/* Main Content Area */}
      <div className="main-content">
        {/* Top Header */}
        <Header
          onTriggerDemo={handleTriggerDemo}
          activeAlertCount={activeAlertCount}
        />

        {/* Real-time Popup Alert Banner */}
        <AlertBanner
          alert={popupAlert}
          onDismiss={() => setPopupAlert(null)}
          onViewPlate={handleSelectPlateToTrack}
        />

        {/* Tab Content Views */}
        {currentTab === 'dashboard' && (
          <DashboardPage
            cameras={cameras}
            recentDetections={recentDetections}
            activeAlerts={alerts.filter((a) => a.status === 'NEW')}
            analytics={analytics}
            onSelectPlate={handleSelectPlateToTrack}
          />
        )}

        {currentTab === 'tracking' && (
          <TrackingPage
            cameras={cameras}
            initialPlate={selectedPlate}
          />
        )}

        {currentTab === 'analytics' && (
          <AnalyticsPage
            analytics={analytics}
          />
        )}

        {currentTab === 'blacklist' && (
          <BlacklistPage
            blacklist={blacklist}
            alerts={alerts}
            onRefresh={refreshData}
          />
        )}

        {currentTab === 'cameras' && (
          <CamerasPage
            cameras={cameras}
            onRefresh={refreshData}
          />
        )}
      </div>
    </div>
  );
};

export default App;
