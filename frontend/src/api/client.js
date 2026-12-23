import alertsMock from '../mocks/alerts.json';
import camerasMock from '../mocks/cameras.json';
import forecastGridsMock from '../mocks/forecast_grids.json';
import forecastsMock from '../mocks/forecasts.json';
import { createReconnectingSocket } from '../utils/reconnect.js';
import { apiBaseUrl, websocketUrl } from '../utils/network.js';

export const API_URL = apiBaseUrl(import.meta.env.VITE_API_URL);
export const USE_MOCKS = (import.meta.env.VITE_USE_MOCKS ?? 'true') === 'true';

// Accounts of the mock mode: the two demonstration accounts of docs/demo.md, plus the
// sign-ups of this page (kept in memory, like the backend keeps them in its database).
const mockAccounts = [
  { username: 'operateur', password: 'emberwatch-operateur', name: 'Opérateur de démo', role: 'operator', requested_role: 'operator', status: 'active', email: null, created_at: null },
  { username: 'admin', password: 'emberwatch-admin', name: 'Administratrice de démo', role: 'admin', requested_role: 'admin', status: 'active', email: null, created_at: null },
];
const MOCK_REFUSALS = {
  pending: 'Compte en attente de validation par un administrateur.',
  rejected: 'Demande de compte refusée par un administrateur.',
  disabled: 'Compte désactivé par un administrateur.',
};

function publicAccount({ password, ...account }) {
  return { ...account };
}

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
  constructor(message, status, detail = '') {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

// The backend's French detail as a sentence: « compte en attente » -> « Compte en attente. »
export function sentence(text) {
  if (!text) return '';
  const trimmed = text.trim();
  const capital = trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
  return /[.!?]$/.test(capital) ? capital : `${capital}.`;
}

// Called when the API no longer knows the session token (it keeps sessions in memory, so a
// restart forgets them): the session provider logs the user out with a clear message instead
// of leaving pages that fail with « erreur 401 ».
let sessionExpired = () => {};
export function onSessionExpired(callback) {
  sessionExpired = callback;
}

async function request(path, options = {}) {
  const headers = { 'Content-Type': 'application/json' };
  if (authToken) headers.Authorization = `Bearer ${authToken}`;
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, { headers, ...options });
  } catch {
    throw new ApiError(
      "Le serveur Saher ne répond pas. Vérifiez qu'il est démarré, puis réessayez.",
      0,
    );
  }
  // a 401 with a token is an unknown session; the sign-in itself answers 401 for a wrong password
  if (response.status === 401 && authToken && path !== '/auth/login') sessionExpired();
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
      typeof detail === 'string' ? detail : '',
    );
  }
  return response.status === 204 ? null : response.json();
}

function mock(path) {
  return Promise.resolve(structuredClone(mocks[path] ?? []));
}

// ---------- session ----------

// Errors of the account routes are shown as the backend's sentence, without the route.
function accountError(error) {
  if (error.status && error.detail) throw new ApiError(sentence(error.detail), error.status, error.detail);
  throw error;
}

export function login(username, password) {
  if (USE_MOCKS) {
    const id = username.trim().toLowerCase();
    const account = mockAccounts.find((a) => a.username === id);
    if (!account || account.password !== password) {
      return Promise.reject(new ApiError('Identifiant ou mot de passe incorrect.', 401));
    }
    if (account.status !== 'active') {
      return Promise.reject(new ApiError(MOCK_REFUSALS[account.status], 403));
    }
    return Promise.resolve({ token: `mock-${account.username}`, user: publicAccount(account) });
  }
  return request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  }).catch(accountError);
}

export function logout() {
  if (USE_MOCKS || !authToken) return Promise.resolve();
  return request('/auth/logout', { method: 'POST' }).catch(() => {});
}

// Sign-up: { name, email, password, requested_role }; the account waits for an admin.
export function register(form) {
  if (USE_MOCKS) {
    const email = form.email.trim().toLowerCase();
    if (mockAccounts.some((a) => a.username === email)) {
      return Promise.reject(new ApiError('Un compte existe déjà avec cette adresse e-mail.', 409));
    }
    const account = {
      username: email,
      email,
      password: form.password,
      name: form.name.trim(),
      role: 'operator',
      requested_role: form.requested_role,
      status: 'pending',
      created_at: new Date().toISOString(),
    };
    mockAccounts.push(account);
    return Promise.resolve(publicAccount(account));
  }
  return request('/auth/register', { method: 'POST', body: JSON.stringify(form) }).catch(
    accountError,
  );
}

// No mail server: both modes answer that the e-mail cannot be sent (503 from the backend).
export function requestPasswordReset(email) {
  if (USE_MOCKS) {
    return Promise.reject(
      new ApiError(
        "L'envoi d'e-mails n'est pas configuré sur ce serveur : demandez à un administrateur de la plateforme.",
        503,
      ),
    );
  }
  return request('/auth/password-reset', {
    method: 'POST',
    body: JSON.stringify({ email }),
  }).catch(accountError);
}

export function getMe() {
  if (USE_MOCKS) {
    const username = (authToken ?? '').replace(/^mock-/, '');
    const account = mockAccounts.find((a) => a.username === username && a.status === 'active');
    return account
      ? Promise.resolve(publicAccount(account))
      : Promise.reject(new ApiError('connexion requise', 401));
  }
  return request('/auth/me');
}

export function getUsers() {
  if (USE_MOCKS) return Promise.resolve(mockAccounts.map(publicAccount));
  return request('/users');
}

// Admin decision on an account: { status: 'active' | 'rejected' | 'disabled' } and/or { role }.
export function reviewUser(username, change) {
  if (USE_MOCKS) {
    const account = mockAccounts.find((a) => a.username === username);
    if (!account) return Promise.reject(new ApiError('Compte introuvable.', 404));
    Object.assign(account, change, {
      reviewed_by: (authToken ?? '').replace(/^mock-/, ''),
      reviewed_at: new Date().toISOString(),
    });
    return Promise.resolve(publicAccount(account));
  }
  return request(`/users/${encodeURIComponent(username)}`, {
    method: 'PATCH',
    body: JSON.stringify(change),
  }).catch(accountError);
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
    url: websocketUrl(API_URL, '/ws/alerts'),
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

// ---------- Saher operations (profile, reset, audit, health, lab, missions) ----------

// The functions below need the Saher server: in the mock mode they answer that honestly.
function live(path, options) {
  if (USE_MOCKS) {
    return Promise.reject(
      new ApiError('Fonction disponible avec le serveur Saher (mode maquette actif).', 503),
    );
  }
  return request(path, options).catch(accountError);
}

const json = (method, body) => ({ method, body: JSON.stringify(body) });

export const getProfile = () => live('/auth/me/profile');
export const saveProfile = (profile) => live('/auth/me/profile', json('PUT', profile));
export const savePhoto = (dataUrl) => live('/auth/me/photo', json('PUT', { data_url: dataUrl }));
export const removePhoto = () => live('/auth/me/photo', { method: 'DELETE' });
export const changePassword = (oldPassword, newPassword) =>
  live('/auth/me/password', json('POST', { old_password: oldPassword, new_password: newPassword }));
export const confirmPasswordReset = (token, password) =>
  live('/auth/password-reset/confirm', json('POST', { token, password }));
export const getUserCard = (username) => live(`/users/${encodeURIComponent(username)}/card`);
export const createResetLink = (username) =>
  live(`/users/${encodeURIComponent(username)}/reset-link`, { method: 'POST' });
export const getAudit = () => live('/audit');
export const getSystemHealth = () => live('/health/system');
export const getThresholdLab = () => live('/lab/threshold');
export const getTriangulation = (alertId) => live(`/alerts/${alertId}/triangulation`);
export const getAlertsTimeline = () => live('/alerts-timeline');
export const createMission = (alertId) => live(`/alerts/${alertId}/mission`, { method: 'POST' });
export const getMissions = () => live('/missions');
export const getFieldMission = (token) => live(`/field/${encodeURIComponent(token)}`);
export const setFieldStatus = (token, status, by) =>
  live(`/field/${encodeURIComponent(token)}/status`, json('POST', { status, by }));

// Time at which a new alert was painted on screen, for the latency of the health page.
export function reportDisplay(alertId, displayedAtMs) {
  if (USE_MOCKS) return Promise.resolve();
  return request('/metrics/display', json('POST', { alert_id: alertId, displayed_at_ms: displayedAtMs })).catch(
    () => {},
  );
}

// Profile photo as an object URL (the route needs the bearer token, so no plain <img src>).
const photoCache = new Map();
export async function getPhotoUrl(username, version = '') {
  if (USE_MOCKS) return null;
  const key = `${username}:${version}`;
  if (!photoCache.has(key)) {
    photoCache.set(
      key,
      fetch(`${API_URL}/users/${encodeURIComponent(username)}/photo`, {
        headers: authToken ? { Authorization: `Bearer ${authToken}` } : {},
      })
        .then((r) => (r.ok ? r.blob() : null))
        .then((blob) => (blob ? URL.createObjectURL(blob) : null))
        .catch(() => null),
    );
  }
  return photoCache.get(key);
}

// Mission and account events (/ws/platform), reconnected like the alert socket.
export function subscribePlatform(onEvent, onStatus = () => {}) {
  if (USE_MOCKS) return () => {};
  return createReconnectingSocket({
    url: websocketUrl(API_URL, '/ws/platform'),
    onMessage: onEvent,
    onStatus,
  });
}
