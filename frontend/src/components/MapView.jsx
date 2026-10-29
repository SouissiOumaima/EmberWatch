import { useEffect } from 'react';
import {
  Circle,
  LayerGroup,
  LayersControl,
  MapContainer,
  Popup,
  TileLayer,
  useMap,
} from 'react-leaflet';
import CameraLayer from './CameraLayer.jsx';
import ForecastLayer from './ForecastLayer.jsx';

const DEFAULT_CENTER = [36.8, 10.18];

// MapContainer ignores later center changes, so the view follows the located alerts here.
function FitToPoints({ points }) {
  const map = useMap();
  const key = points.map((p) => p.join(',')).join(';');

  useEffect(() => {
    if (points.length === 1) {
      map.setView(points[0], 12);
    } else if (points.length > 1) {
      map.fitBounds(points, { padding: [40, 40], maxZoom: 13 });
    }
    // Only refit when the set of positions changes, not on every status update.
  }, [map, key]);

  return null;
}

export default function MapView({ alerts, cameras, forecasts, grids }) {
  const located = alerts.filter((a) => a.location);
  const points = [
    ...located.map((a) => [a.location.lat, a.location.lon]),
    ...cameras.map((c) => [c.lat, c.lon]),
  ];

  return (
    <MapContainer center={DEFAULT_CENTER} zoom={11} className="map">
      <TileLayer
        attribution="&copy; OpenStreetMap contributors"
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <FitToPoints points={points} />
      <LayersControl position="topright">
        <LayersControl.Overlay checked name="Spread forecast">
          <ForecastLayer forecasts={forecasts} grids={grids} />
        </LayersControl.Overlay>
        <LayersControl.Overlay checked name="Cameras">
          <CameraLayer cameras={cameras} alerts={alerts} />
        </LayersControl.Overlay>
        <LayersControl.Overlay checked name="Detections">
          <LayerGroup>
            {located.map((a) => (
              <Circle
                key={a.alert_id}
                center={[a.location.lat, a.location.lon]}
                radius={a.location.uncertainty_m}
                pathOptions={{ color: a.status === 'DISMISSED' ? '#8c959f' : '#d1242f' }}
              >
                <Popup>
                  <strong>{a.camera_id}</strong>
                  <br />
                  Approximate location ({a.location.method}, &plusmn;{a.location.uncertainty_m} m)
                  <br />
                  Confidence {Math.round(a.confidence * 100)}% &middot; {a.status}
                </Popup>
              </Circle>
            ))}
          </LayerGroup>
        </LayersControl.Overlay>
      </LayersControl>
    </MapContainer>
  );
}
