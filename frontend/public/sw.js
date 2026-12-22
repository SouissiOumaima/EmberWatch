// Minimal service worker of Saher: it makes the field page installable as an app (PWA).
// No offline cache: the alert data must always be fresh, so every request goes to the network.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', () => {});
