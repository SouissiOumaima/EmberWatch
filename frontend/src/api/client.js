import alertsMock from '../mocks/alerts.json';
import camerasMock from '../mocks/cameras.json';
import forecastGridsMock from '../mocks/forecast_grids.json';
import forecastsMock from '../mocks/forecasts.json';
import { createReconnectingSocket } from '../utils/reconnect.js';

export const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';
export const USE_MOCKS = (import.meta.env.VITE_USE_MOCKS ?? 'true') === 'true';

const mocks = {
  '/alerts': alertsMock,
  '/forecasts': forecastsMock,
};

async function request(path, options = {}) {
  const response = await fetch(`${API_URL}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!response.ok) {
    throw new Error(`${options.method ?? 'GET'} ${path} failed: ${response.status}`);
  }
  return response.json();
}

function mock(path) {
  return Promise.resolve(structuredClone(mocks[path] ?? []));
}

export function getAlerts() {
  return USE_MOCKS ? mock('/alerts') : request('/alerts');
}

export function getForecasts() {
  return USE_MOCKS ? mock('/forecasts') : request('/forecasts');
}

// Camera metadata (CameraMeta contract). The alerts API (I3) has no cameras endpoint yet,
// so the mock is used in both modes.
export function getCameras() {
  return Promise.resolve(structuredClone(camerasMock));
}

// Probability grids keyed by forecast_id. Mock only: the backend will serve map tiles instead.
export function getForecastGrids() {
  return Promise.resolve(USE_MOCKS ? structuredClone(forecastGridsMock) : {});
}

// `details` holds the optional Decision fields: { reason_code, reason } for a dismissal
// (built by dismissalPayload in constants/dismissReasons.js).
export function decideAlert(alertId, decision, details = {}) {
  if (USE_MOCKS) {
    const alert = alertsMock.find((a) => a.alert_id === alertId);
    const status = decision === 'CONFIRM' ? 'CONFIRMED' : 'DISMISSED';
    return Promise.resolve({ ...alert, status });
  }
  return request(`/alerts/${alertId}/decision`, {
    method: 'POST',
    body: JSON.stringify({ decision, ...details }),
  });
}

// Live alerts on /ws/alerts, reconnected automatically with backoff after a drop.
// `onStatus` receives { status, attempt, delayMs? } (see utils/reconnect.js).
export function subscribeAlerts(onAlert, onStatus = () => {}) {
  if (USE_MOCKS) {
    onStatus({ status: 'mock', attempt: 0 });
    return () => {};
  }
  return createReconnectingSocket({
    url: `${API_URL.replace(/^http/, 'ws')}/ws/alerts`,
    onMessage: onAlert,
    onStatus,
  });
}
