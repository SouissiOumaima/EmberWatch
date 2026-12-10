// The view follows the located alerts that still need a decision, then any located alert,
// and only shows the whole camera network when there is no located alert. Mixing both would
// zoom out to fit cameras far from the fire (the I5 network has 123 cameras).
// Each alert counts with its whole uncertainty circle, so a coarse position (± 10 km from the
// camera-position stub of locate()) is framed entirely instead of filling the map.
const METERS_PER_DEGREE = 111_320;

function circleCorners({ lat, lon, uncertainty_m: radius = 0 }) {
  const dLat = radius / METERS_PER_DEGREE;
  const dLon = radius / (METERS_PER_DEGREE * Math.max(Math.cos((lat * Math.PI) / 180), 0.01));
  return [
    [lat - dLat, lon - dLon],
    [lat + dLat, lon + dLon],
  ];
}

export function viewPoints(located, cameras) {
  const pending = located.filter((a) => a.status === 'PENDING_CONFIRMATION');
  const focus = pending.length ? pending : located;
  if (focus.length) return focus.flatMap((a) => circleCorners(a.location));
  return cameras.map((c) => [c.lat, c.lon]);
}
