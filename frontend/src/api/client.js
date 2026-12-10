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

// Camera metadata (CameraMeta contract, I5 file of member 3), served read-only on /cameras.
export function getCameras() {
  return USE_MOCKS ? Promise.resolve(structuredClone(camerasMock)) : request('/cameras');
}

// Probability grids keyed by forecast_id, from GET /forecasts/{id}/grid (block means of the
// forecast GeoTIFF). A forecast whose raster is missing (404) or unsupported (422) gets no
// grid, so its map layer stays off and the panel says the layer is not available.
export async function getForecastGrids(forecasts = [], fetchGrid = fetchForecastGrid) {
  if (USE_MOCKS) {
    return structuredClone(forecastGridsMock);
  }
  const entries = await Promise.all(
    forecasts.map(async (f) => [f.forecast_id, await fetchGrid(f.forecast_id)]),
  );
  return Object.fromEntries(entries.filter(([, grid]) => grid));
}

export async function fetchForecastGrid(forecastId) {
  const response = await fetch(`${API_URL}/forecasts/${forecastId}/grid`);
  if (response.status === 404 || response.status === 422) {
    return null;
  }
  if (!response.ok) {
    throw new Error(`GET /forecasts/${forecastId}/grid failed: ${response.status}`);
  }
  return response.json();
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
