import { LayerGroup } from 'react-leaflet';

// Placeholder: the probability rasters will be served as map tiles by the backend.
// Each forecast must display its date (issued_for) and model version.
export default function ForecastLayer({ forecasts }) {
  return <LayerGroup key={forecasts.map((f) => f.forecast_id).join(',')} />;
}
