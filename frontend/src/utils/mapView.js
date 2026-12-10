// The view follows the located alerts that still need a decision, then any located alert,
// and only shows the whole camera network when there is no located alert. Mixing both would
// zoom out to fit cameras far from the fire (the I5 network has 123 cameras).
export function viewPoints(located, cameras) {
  const pending = located.filter((a) => a.status === 'PENDING_CONFIRMATION');
  const focus = pending.length ? pending : located;
  if (focus.length) return focus.map((a) => [a.location.lat, a.location.lon]);
  return cameras.map((c) => [c.lat, c.lon]);
}
