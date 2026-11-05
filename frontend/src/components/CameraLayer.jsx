import { CircleMarker, LayerGroup, Polygon, Popup } from 'react-leaflet';

const VIEW_RADIUS_M = 6000;
const METRES_PER_DEGREE = 111320;

// Wedge covering the horizontal field of view, drawn VIEW_RADIUS_M long (display only).
export function fieldOfView(camera, radius = VIEW_RADIUS_M, steps = 12) {
  const start = camera.heading_deg - camera.hfov_deg / 2;
  const cosLat = Math.cos((camera.lat * Math.PI) / 180);
  const points = [[camera.lat, camera.lon]];
  for (let i = 0; i <= steps; i += 1) {
    const bearing = ((start + (camera.hfov_deg * i) / steps) * Math.PI) / 180;
    points.push([
      camera.lat + (radius * Math.cos(bearing)) / METRES_PER_DEGREE,
      camera.lon + (radius * Math.sin(bearing)) / (METRES_PER_DEGREE * cosLat),
    ]);
  }
  return points;
}

function cameraStatus(cameraId, alerts) {
  const own = alerts.filter((a) => a.camera_id === cameraId);
  if (own.some((a) => a.status === 'PENDING_CONFIRMATION')) {
    return { label: 'alert pending confirmation', color: '#d1242f' };
  }
  if (own.some((a) => a.status === 'CONFIRMED')) {
    return { label: 'confirmed fire in view', color: '#bc4c00' };
  }
  return { label: 'no active alert', color: '#0969da' };
}

export default function CameraLayer({ cameras, alerts }) {
  return (
    <LayerGroup>
      {cameras.map((camera) => {
        const status = cameraStatus(camera.camera_id, alerts);
        return (
          <LayerGroup key={camera.camera_id}>
            <Polygon
              positions={fieldOfView(camera)}
              pathOptions={{ color: status.color, weight: 1, fillOpacity: 0.06 }}
              interactive={false}
            />
            <CircleMarker
              center={[camera.lat, camera.lon]}
              radius={7}
              pathOptions={{ color: '#fff', weight: 2, fillColor: status.color, fillOpacity: 1 }}
            >
              <Popup>
                <strong>{camera.camera_id}</strong>
                <br />
                {camera.lat.toFixed(4)}, {camera.lon.toFixed(4)} &middot; {camera.height_m} m
                <br />
                Heading {camera.heading_deg}&deg; &middot; field of view {camera.hfov_deg}&deg;
                <br />
                <span style={{ color: status.color }}>{status.label}</span>
              </Popup>
            </CircleMarker>
          </LayerGroup>
        );
      })}
    </LayerGroup>
  );
}
