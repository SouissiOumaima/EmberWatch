import { LayerGroup, Rectangle, Tooltip } from 'react-leaflet';
import { MIN_DISPLAYED_PROBABILITY, probabilityColor } from '../utils/probability.js';

// Placeholder: draws the mock probability grids cell by cell. The backend will later serve
// the forecast GeoTIFFs as map tiles. Row 0 of a grid is its northern edge.
function gridCells(grid) {
  const [[south, west], [north, east]] = grid.bounds;
  const rows = grid.probabilities.length;
  const cols = grid.probabilities[0]?.length ?? 0;
  const dLat = (north - south) / rows;
  const dLon = (east - west) / cols;
  const cells = [];
  grid.probabilities.forEach((row, r) => {
    row.forEach((p, c) => {
      if (p >= MIN_DISPLAYED_PROBABILITY) {
        const top = north - r * dLat;
        const left = west + c * dLon;
        cells.push({
          key: `${r}-${c}`,
          p,
          bounds: [
            [top - dLat, left],
            [top, left + dLon],
          ],
        });
      }
    });
  });
  return cells;
}

export default function ForecastLayer({ forecasts, grids }) {
  return (
    <LayerGroup>
      {forecasts
        .filter((f) => grids[f.forecast_id])
        .map((f) =>
          gridCells(grids[f.forecast_id]).map((cell) => (
            <Rectangle
              key={`${f.forecast_id}-${cell.key}`}
              bounds={cell.bounds}
              pathOptions={{
                stroke: false,
                fillColor: probabilityColor(cell.p),
                fillOpacity: 0.25 + 0.5 * cell.p,
              }}
            >
              <Tooltip sticky>
                {f.fire_event_id} &middot; {f.issued_for} &middot; p = {cell.p.toFixed(2)}
                <br />
                {f.model}
              </Tooltip>
            </Rectangle>
          )),
        )}
    </LayerGroup>
  );
}
