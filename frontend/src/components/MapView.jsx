import { Circle, LayerGroup, LayersControl, MapContainer, Popup, TileLayer } from 'react-leaflet';
import ForecastLayer from './ForecastLayer.jsx';

const DEFAULT_CENTER = [36.8, 10.18];

export default function MapView({ alerts, forecasts }) {
  const located = alerts.filter((a) => a.location);
  const center = located.length
    ? [located[0].location.lat, located[0].location.lon]
    : DEFAULT_CENTER;

  return (
    <MapContainer center={center} zoom={11} className="map">
      <TileLayer
        attribution="&copy; OpenStreetMap contributors"
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <LayersControl position="topright">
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
                  Confidence {Math.round(a.confidence * 100)}%
                </Popup>
              </Circle>
            ))}
          </LayerGroup>
        </LayersControl.Overlay>
        <LayersControl.Overlay checked name="Spread forecast">
          <ForecastLayer forecasts={forecasts} />
        </LayersControl.Overlay>
      </LayersControl>
    </MapContainer>
  );
}
