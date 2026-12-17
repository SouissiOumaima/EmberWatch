import alertsMock from '../mocks/alerts.json';
import camerasMock from '../mocks/cameras.json';
import forecastGridsMock from '../mocks/forecast_grids.json';
import forecastsMock from '../mocks/forecasts.json';
import { createReconnectingSocket } from '../utils/reconnect.js';

export const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';
export const USE_MOCKS = (import.meta.env.VITE_USE_MOCKS ?? 'true') === 'true';

// Demonstration accounts of the mock mode, the same as the backend's (docs/demo.md).
const MOCK_USERS = {
  operateur: { password: 'emberwatch-operateur', name: 'Opérateur de démo', role: 'operator' },
  admin: { password: 'emberwatch-admin', name: 'Administratrice de démo', role: 'admin' },
};

const mocks = {
  '/alerts': alertsMock,
  '/forecasts': forecastsMock,
};
const mockCameraEdits = {};
const mockDecisions = [];

let authToken = null;

// Token of the logged-in user, sent as a bearer token (set by the session provider).
export function setAuthToken(token) {
  authToken = token;
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, options = {}) {
  const headers = { 'Content-Type': 'application/json' };
  if (authToken) headers.Authorization = `Bearer ${authToken}`;
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, { headers, ...options });
  } catch {
    throw new ApiError(
      "Le serveur EmberWatch ne répond pas. Vérifiez qu'il est démarré, puis réessayez.",
      0,
    );
  }
  if (!response.ok) {
    let detail = '';
    try {
      detail = (await response.json()).detail ?? '';
    } catch {
      /* no JSON body */
    }
    throw new ApiError(
      `${options.method ?? 'GET'} ${path} : erreur ${response.status}${
        typeof detail === 'string' && detail ? ` (${detail})` : ''
      }`,
      response.status,
    );
  }
  return response.status === 204 ? null : response.json();
}

function mock(path) {
  return Promise.resolve(structuredClone(mocks[path] ?? []));
}

// ---------- session ----------

export function login(username, password) {
  if (USE_MOCKS) {
    const user = MOCK_USERS[username];
    if (!user || user.password !== password) {
      return Promise.reject(new ApiError('Identifiant ou mot de passe incorrect.', 401));
    }
    return Promise.resolve({
      token: `mock-${username}`,
      user: { username, name: user.name, role: user.role },
    });
  }
  return request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  }).catch((error) => {
    if (error.status === 401) throw new ApiError('Identifiant ou mot de passe incorrect.', 401);
    throw error;
  });
}

export function getMe() {
  if (USE_MOCKS) {
    const username = (authToken ?? '').replace(/^mock-/, '');
    const user = MOCK_USERS[username];
    return user
      ? Promise.resolve({ username, name: user.name, role: user.role })
      : Promise.reject(new ApiError('connexion requise', 401));
  }
  return request('/auth/me');
}

export function getUsers() {
  if (USE_MOCKS) {
    return Promise.resolve(
      Object.entries(MOCK_USERS).map(([username, u]) => ({ username, name: u.name, role: u.role })),
    );
  }
  return request('/users');
}

// ---------- alerts ----------

export function getAlerts() {
  return USE_MOCKS ? mock('/alerts') : request('/alerts');
}

export function getAlertHistory(alertId) {
  if (USE_MOCKS) {
    const events = [{ kind: 'received', at: null }];
    mockDecisions
      .filter((d) => d.alert_id === alertId)
      .forEach((d) => events.push({ kind: 'decision', at: d.decided_at, ...d }));
    return Promise.resolve(events);
  }
  return request(`/alerts/${alertId}/history`);
}

export function getDecisions() {
  return USE_MOCKS ? Promise.resolve(structuredClone(mockDecisions)) : request('/decisions');
}

// Alert box in the pixels of the preprocessed evidence frames, or null when it cannot be
// computed (camera missing from the I5 file, mock mode).
export async function getEvidenceBox(alertId) {
  if (USE_MOCKS) return null;
  try {
    return await request(`/alerts/${alertId}/evidence-box`);
  } catch (error) {
    if (error.status === 404) return null;
    throw error;
  }
}

// `details` holds the optional Decision fields: { reason_code, reason } for a dismissal
// (dismissalPayload in constants/dismissReasons.js) and the operator.
export function decideAlert(alertId, decision, details = {}) {
  if (USE_MOCKS) {
    const alert = alertsMock.find((a) => a.alert_id === alertId);
    const status = decision === 'CONFIRM' ? 'CONFIRMED' : 'DISMISSED';
    mockDecisions.push({
      alert_id: alertId,
      camera_id: alert?.camera_id ?? null,
      received_at: null,
      decided_at: new Date().toISOString(),
      decision,
      reason_code: null,
      reason: null,
      operator: null,
      ...details,
    });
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

// ---------- cameras ----------

// Camera metadata (CameraMeta contract, I5 file of member 3), served on /cameras.
export function getCameras() {
  if (USE_MOCKS) {
    const byId = Object.fromEntries(camerasMock.map((c) => [c.camera_id, c]));
    return Promise.resolve(structuredClone(Object.values({ ...byId, ...mockCameraEdits })));
  }
  return request('/cameras');
}

export function saveCamera(camera, isNew) {
  if (USE_MOCKS) {
    mockCameraEdits[camera.camera_id] = camera;
    return Promise.resolve(camera);
  }
  return isNew
    ? request('/cameras', { method: 'POST', body: JSON.stringify(camera) })
    : request(`/cameras/${encodeURIComponent(camera.camera_id)}`, {
        method: 'PUT',
        body: JSON.stringify(camera),
      });
}

// ---------- forecasts ----------

export function getForecasts() {
  return USE_MOCKS ? mock('/forecasts') : request('/forecasts');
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
    throw new Error(`GET /forecasts/${forecastId}/grid : erreur ${response.status}`);
  }
  return response.json();
}
