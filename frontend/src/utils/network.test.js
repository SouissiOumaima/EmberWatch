import { describe, expect, it } from 'vitest';
import { apiBaseUrl, missionUrl, publicBaseUrl, websocketUrl } from './network.js';

describe('network addresses', () => {
  it('uses the configured API URL without trailing slash', () => {
    expect(apiBaseUrl('http://192.168.1.20:8000/', { hostname: 'x', protocol: 'http:' })).toBe(
      'http://192.168.1.20:8000',
    );
  });

  it('defaults the API to the page host on port 8000', () => {
    expect(apiBaseUrl(undefined, { hostname: '192.168.1.20', protocol: 'http:' })).toBe('http://192.168.1.20:8000');
    expect(apiBaseUrl('  ', { hostname: 'saher.example', protocol: 'https:' })).toBe('https://saher.example:8000');
    expect(apiBaseUrl(undefined, undefined)).toBe('http://localhost:8000');
  });

  it('derives the WebSocket URL from the API URL', () => {
    expect(websocketUrl('http://192.168.1.20:8000', '/ws/alerts')).toBe('ws://192.168.1.20:8000/ws/alerts');
    expect(websocketUrl('https://api.example/', '/ws/platform')).toBe('wss://api.example/ws/platform');
  });

  it('builds the mission link from the public URL, else the page origin', () => {
    expect(publicBaseUrl('http://192.168.1.20:5173/', 'http://localhost:5173')).toBe('http://192.168.1.20:5173');
    expect(publicBaseUrl('', 'http://localhost:5173')).toBe('http://localhost:5173');
    expect(missionUrl('/terrain/abc', 'http://192.168.1.20:5173/')).toBe('http://192.168.1.20:5173/terrain/abc');
    expect(missionUrl('terrain/abc', 'http://h')).toBe('http://h/terrain/abc');
  });
});
