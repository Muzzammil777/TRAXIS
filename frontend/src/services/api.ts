import axios from 'axios';
import type {
  Camera,
  Vehicle,
  Detection,
  TrajectoryResponse,
  MacroAnalytics,
  BlacklistEntry,
  AlertEntry
} from '../types';

const API_BASE_URL = 'http://localhost:8000/api/v1';

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

export const api = {
  // Cameras
  getCameras: async (): Promise<Camera[]> => {
    const res = await apiClient.get<Camera[]>('/cameras');
    return res.data;
  },
  getCamera: async (id: string): Promise<Camera> => {
    const res = await apiClient.get<Camera>(`/cameras/${id}`);
    return res.data;
  },
  registerCamera: async (data: Partial<Camera>): Promise<Camera> => {
    const res = await apiClient.post<Camera>('/cameras', data);
    return res.data;
  },
  updateCamera: async (id: string, data: Partial<Camera>): Promise<Camera> => {
    const res = await apiClient.put<Camera>(`/cameras/${id}`, data);
    return res.data;
  },
  testCamera: async (id: string) => {
    const res = await apiClient.post(`/cameras/${id}/test`);
    return res.data;
  },

  // Vehicles & Identity
  getVehicles: async (query?: string, skip = 0, limit = 50): Promise<Vehicle[]> => {
    const res = await apiClient.get<Vehicle[]>('/vehicles', {
      params: { query, skip, limit },
    });
    return res.data;
  },
  getVehicle: async (plateNumber: string): Promise<Vehicle> => {
    const res = await apiClient.get<Vehicle>(`/vehicles/${plateNumber}`);
    return res.data;
  },

  // Detections
  getDetections: async (cameraId?: string, plateNumber?: string, limit = 50): Promise<Detection[]> => {
    const res = await apiClient.get<Detection[]>('/detections', {
      params: { camera_id: cameraId, plate_number: plateNumber, limit },
    });
    return res.data;
  },
  injectDetection: async (data: any): Promise<Detection> => {
    const res = await apiClient.post<Detection>('/detections/inject', data);
    return res.data;
  },

  // Trajectory Reconstruction
  getTrajectory: async (plateNumber: string): Promise<TrajectoryResponse> => {
    const res = await apiClient.get<TrajectoryResponse>(`/trajectory/${plateNumber}`);
    return res.data;
  },

  // Macro Traffic Analytics
  getMacroAnalytics: async (): Promise<MacroAnalytics> => {
    const res = await apiClient.get<MacroAnalytics>('/analytics/macro');
    return res.data;
  },

  // Blacklist
  getBlacklist: async (): Promise<BlacklistEntry[]> => {
    const res = await apiClient.get<BlacklistEntry[]>('/blacklist');
    return res.data;
  },
  addToBlacklist: async (data: { plate_number: string; reason: string; severity: string; notes?: string }): Promise<BlacklistEntry> => {
    const res = await apiClient.post<BlacklistEntry>('/blacklist', data);
    return res.data;
  },
  updateBlacklist: async (id: string, data: Partial<BlacklistEntry>): Promise<BlacklistEntry> => {
    const res = await apiClient.put<BlacklistEntry>(`/blacklist/${id}`, data);
    return res.data;
  },
  deleteBlacklist: async (id: string): Promise<void> => {
    await apiClient.delete(`/blacklist/${id}`);
  },

  // Alerts
  getAlerts: async (status?: string, limit = 50): Promise<AlertEntry[]> => {
    const res = await apiClient.get<AlertEntry[]>('/alerts', {
      params: { status, limit },
    });
    return res.data;
  },
  updateAlert: async (id: string, status: string): Promise<AlertEntry> => {
    const res = await apiClient.patch<AlertEntry>(`/alerts/${id}`, { status });
    return res.data;
  },

  // Official Scenario Simulation (A -> B -> D)
  simulateDemoTrip: async (plateNumber: string, vehicleType = 'CAR', isBlacklisted = false) => {
    const res = await apiClient.post('/stream/simulate-demo-trip', null, {
      params: {
        plate_number: plateNumber,
        vehicle_type: vehicleType,
        is_blacklisted: isBlacklisted,
      },
    });
    return res.data;
  },
};
