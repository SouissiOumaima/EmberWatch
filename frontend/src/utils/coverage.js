// Camera coverage: the union of the viewing cones (horizontal field of view, limited range).
// The range is a parameter: FIgLib gives no detection range, so the default is a hypothesis.
export const DEFAULT_RANGE_KM = 20; // documented in docs/rapport_ui.md (hypothesis, not a measure)
const R = 6371000;
const rad = (d) => (d * Math.PI) / 180;

export function distanceM(lat1, lon1, lat2, lon2) {
  const x = rad(lon2 - lon1) * Math.cos(rad((lat1 + lat2) / 2));
  const y = rad(lat2 - lat1);
  return Math.hypot(x, y) * R;
}

export function bearingDeg(lat1, lon1, lat2, lon2) {
  const y = Math.sin(rad(lon2 - lon1)) * Math.cos(rad(lat2));
  const x = Math.cos(rad(lat1)) * Math.sin(rad(lat2)) - Math.sin(rad(lat1)) * Math.cos(rad(lat2)) * Math.cos(rad(lon2 - lon1));
  return ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360;
}

// Is the point inside the cone of `camera` (heading_deg, hfov_deg; 360° for a full tower)?
export function inCone(camera, lat, lon, rangeM) {
  if (distanceM(camera.lat, camera.lon, lat, lon) > rangeM) return false;
  if (camera.hfov_deg >= 360) return true;
  const diff = Math.abs(((bearingDeg(camera.lat, camera.lon, lat, lon) - camera.heading_deg + 540) % 360) - 180);
  return diff <= camera.hfov_deg / 2;
}

// Grid over `bounds` [[south, west], [north, east]]: each cell is covered when its centre is
// seen by at least one camera. `share` is the covered fraction of the cells.
export function coverageGrid(cameras, bounds, rangeM, cellsPerSide = 40) {
  const [[south, west], [north, east]] = bounds;
  const dLat = (north - south) / cellsPerSide;
  const dLon = (east - west) / cellsPerSide;
  const cells = [];
  let covered = 0;
  for (let r = 0; r < cellsPerSide; r += 1) {
    for (let c = 0; c < cellsPerSide; c += 1) {
      const lat = south + (r + 0.5) * dLat;
      const lon = west + (c + 0.5) * dLon;
      const seen = cameras.some((cam) => inCone(cam, lat, lon, rangeM));
      if (seen) covered += 1;
      cells.push({
        key: `${r}-${c}`,
        covered: seen,
        bounds: [
          [south + r * dLat, west + c * dLon],
          [south + (r + 1) * dLat, west + (c + 1) * dLon],
        ],
      });
    }
  }
  return { cells, share: cells.length ? covered / cells.length : 0 };
}

// Box around the cameras, with a margin of one range.
export function camerasBounds(cameras, rangeM) {
  if (!cameras.length) return null;
  const lats = cameras.map((c) => c.lat);
  const lons = cameras.map((c) => c.lon);
  const dLat = rangeM / 111320;
  const midLat = (Math.min(...lats) + Math.max(...lats)) / 2;
  const dLon = rangeM / (111320 * Math.cos(rad(midLat)));
  return [
    [Math.min(...lats) - dLat, Math.min(...lons) - dLon],
    [Math.max(...lats) + dLat, Math.max(...lons) + dLon],
  ];
}
