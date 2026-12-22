// Addresses of the platform, from the Vite environment with safe defaults.
// VITE_API_URL: API base (the WebSocket follows it, http -> ws, https -> wss).
// VITE_PUBLIC_URL: address other devices use to open Saher (field-mission QR code); by default
// the address of the current page.

const trimSlash = (url) => url.replace(/\/+$/, '');

// API base: the configured URL, else the host of the page on port 8000 (so a phone that opens
// http://<pc-ip>:5173 also reaches the API of the same PC).
export function apiBaseUrl(configured, location = globalThis.location) {
  if (configured && configured.trim()) return trimSlash(configured.trim());
  if (location?.hostname) return `${location.protocol === 'https:' ? 'https' : 'http'}://${location.hostname}:8000`;
  return 'http://localhost:8000';
}

export function websocketUrl(apiUrl, path) {
  return `${trimSlash(apiUrl).replace(/^http/, 'ws')}${path}`;
}

export function publicBaseUrl(configured, origin = globalThis.location?.origin ?? '') {
  return trimSlash(configured && configured.trim() ? configured.trim() : origin);
}

export function missionUrl(path, base) {
  return `${trimSlash(base)}${path.startsWith('/') ? path : `/${path}`}`;
}
