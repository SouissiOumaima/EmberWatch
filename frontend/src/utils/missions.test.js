import { describe, expect, it } from 'vitest';
import { canMoveTo, imageDateFromFrame, isLocalOrigin, itineraryUrl, missionLabel, missionStep } from './missions.js';

describe('missions', () => {
  it('orders the statuses and only moves forward', () => {
    expect(missionStep('created')).toBe(0);
    expect(missionStep('contained')).toBe(3);
    expect(canMoveTo('created', 'en_route')).toBe(true);
    expect(canMoveTo('on_site', 'en_route')).toBe(false);
    expect(canMoveTo('contained', 'contained')).toBe(false);
    expect(missionLabel('on_site')).toBe('Équipe sur place');
    expect(missionLabel('autre')).toBe('autre');
  });
  it('builds a Google Maps itinerary', () => {
    expect(itineraryUrl(36.8, 9.123456789)).toBe(
      'https://www.google.com/maps/dir/?api=1&destination=36.800000,9.123457',
    );
  });
  it('flags local addresses that a phone cannot open', () => {
    expect(isLocalOrigin('http://localhost:5173')).toBe(true);
    expect(isLocalOrigin('http://127.0.0.1:5173')).toBe(true);
    expect(isLocalOrigin('http://192.168.1.20:5173')).toBe(false);
  });
  it('reads the date of the FIgLib image from its name', () => {
    // buff-s-mobo-c: FIgLib dates this sequence on 15 October 2026
    const d = imageDateFromFrame('20261015_HendersonFire_buff-s-mobo-c/1792094719_+00000.jpg');
    expect(d.toISOString()).toBe('2026-10-15T20:05:19.000Z');
    expect(imageDateFromFrame('x/1532980000_-00060.jpg').getUTCFullYear()).toBe(2018);
    expect(imageDateFromFrame('frame.jpg')).toBeNull();
    expect(imageDateFromFrame(undefined)).toBeNull();
  });
});
