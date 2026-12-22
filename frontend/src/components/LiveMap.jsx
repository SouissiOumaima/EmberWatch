import { useEffect, useMemo } from 'react';
import L from 'leaflet';
import {
  Circle,
  CircleMarker,
  LayerGroup,
  LayersControl,
  MapContainer,
  Marker,
  Polygon,
  Polyline,
  Rectangle,
  TileLayer,
  Tooltip,
  useMap,
} from 'react-leaflet';
import { usePrefs } from '../state/session.jsx';
import MapFocus from './MapFocus.jsx';
import BasemapStatus from './BasemapStatus.jsx';
import { viewPoints } from '../utils/mapView.js';
import { MIN_DISPLAYED_PROBABILITY, PROBABILITY_BINS, probabilityColor } from '../utils/probability.js';
import { STATUS_LABELS } from '../utils/platform.js';
import { scenarioCaption } from '../utils/scenario.js';

const METRES_PER_DEGREE = 111320;

// Colours of the alert markers, by status (same as the badges).
export const STATUS_COLORS = {
  PENDING_CONFIRMATION: '#c40012',
  CONFIRMED: '#c77700',
  DISMISSED: '#8a948e',
};
const STATUS_LEGEND = [
  ['En attente', STATUS_COLORS.PENDING_CONFIRMATION],
  ['Confirmée', STATUS_COLORS.CONFIRMED],
  ['Rejetée', STATUS_COLORS.DISMISSED],
];
const VIEW_RADIUS_M = 8000; // length of the drawn field of view (display only)
const RAY_LENGTH_M = 15000; // length of the camera -> smoke line when the distance is unknown

// Light and dark grey canvases (same spirit as CARTO Positron, which now needs an API key).
export const BASEMAPS = {
  light: {
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Fond &copy; Esri, HERE, Garmin, &copy; OpenStreetMap',
    maxNativeZoom: 16,
  },
  dark: {
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Fond &copy; Esri, HERE, Garmin, &copy; OpenStreetMap',
    maxNativeZoom: 16,
  },
  satellite: {
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Imagerie &copy; Esri, Maxar, Earthstar Geographics',
  },
};

export function destination(lat, lon, bearingDeg, metres) {
  const b = (bearingDeg * Math.PI) / 180;
  const cosLat = Math.cos((lat * Math.PI) / 180);
  return [
    lat + (metres * Math.cos(b)) / METRES_PER_DEGREE,
    lon + (metres * Math.sin(b)) / (METRES_PER_DEGREE * cosLat),
  ];
}

// Wedge covering the horizontal field of view of a camera.
export function fieldOfView(camera, radius = VIEW_RADIUS_M, steps = 12) {
  const start = camera.heading_deg - camera.hfov_deg / 2;
  const points = [[camera.lat, camera.lon]];
  for (let i = 0; i <= steps; i += 1) {
    points.push(destination(camera.lat, camera.lon, start + (camera.hfov_deg * i) / steps, radius));
  }
  return points;
}

// Cells of a probability grid (row 0 = northern edge) above the first legend bin.
export function forecastCells(grid) {
  const [[south, west], [north, east]] = grid.bounds;
  const rows = grid.probabilities.length;
  const cols = grid.probabilities[0]?.length ?? 0;
  const dLat = (north - south) / rows;
  const dLon = (east - west) / cols;
  const cells = [];
  grid.probabilities.forEach((row, r) =>
    row.forEach((p, c) => {
      if (p >= MIN_DISPLAYED_PROBABILITY) {
        const top = north - r * dLat;
        const left = west + c * dLon;
        cells.push({ key: `${r}-${c}`, p, bounds: [[top - dLat, left], [top, left + dLon]] });
      }
    }),
  );
  return cells;
}

function alertIcon(alert, isNew, selected) {
  const size = selected ? 22 : 16;
  const color =
    alert.status === 'PENDING_CONFIRMATION' ? 'var(--red)' : alert.status === 'CONFIRMED' ? '#c77700' : '#8a948e';
  return L.divIcon({
    className: '',
    iconSize: [size, size],
    html: `<div class="pulse-marker${isNew ? ' new' : ''}" style="width:${size}px;height:${size}px"><span style="background:${color}"></span></div>`,
  });
}

// MapContainer ignores later center changes: the view follows the data here.
function FitToPoints({ points }) {
  const map = useMap();
  const key = points.map((p) => p.join(',')).join(';');
  useEffect(() => {
    if (points.length === 1) map.setView(points[0], 12);
    else if (points.length > 1) map.fitBounds(points, { padding: [40, 40], maxZoom: 13 });
    // refit only when the set of positions changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, key]);
  return null;
}

export function ProbabilityLegend() {
  return (
    <div className="legend-row" aria-label="Légende de la probabilité de feu le lendemain">
      {PROBABILITY_BINS.map((bin) => (
        <span key={bin.min} className="legend-row">
          <span className="legend-swatch" style={{ background: bin.color }} />≥ {String(bin.min).replace('.', ',')}
        </span>
      ))}
    </div>
  );
}

export default function LiveMap({
  alerts,
  cameras,
  forecasts = [],
  grids = {},
  newIds = {},
  selectedId = null,
  onSelect = () => {},
  points: forcedPoints = null,
  showLegend = true,
  children = null,
}) {
  const { theme } = usePrefs();
  const located = alerts.filter((a) => a.location);
  const points = forcedPoints ?? viewPoints(located, cameras);
  const cameraById = useMemo(() => Object.fromEntries(cameras.map((c) => [c.camera_id, c])), [cameras]);
  const withGrid = forecasts.filter((f) => grids[f.forecast_id]);
  // « Whittier 2017 (détection) / Alisal 2021 (prévision) »: what the map mixes, said on screen
  const caption = scenarioCaption(alerts, withGrid);
  const base = theme === 'dark' ? BASEMAPS.dark : BASEMAPS.light;
  const cameraColor = theme === 'dark' ? '#4caf7d' : '#1f5f3f';

  return (
    <>
      <MapContainer center={[36.8, 9.2]} zoom={8} className="map" scrollWheelZoom>
        <MapFocus />
        <BasemapStatus />
        <FitToPoints points={points} />
        <LayersControl position="topright">
          <LayersControl.BaseLayer checked name="Plan (clair)">
            <TileLayer
              key={theme}
              url={base.url}
              attribution={base.attribution}
              maxNativeZoom={base.maxNativeZoom}
              maxZoom={18}
            />
          </LayersControl.BaseLayer>
          <LayersControl.BaseLayer name="Satellite">
            <TileLayer
              url={BASEMAPS.satellite.url}
              attribution={BASEMAPS.satellite.attribution}
              maxZoom={18}
            />
          </LayersControl.BaseLayer>
          <LayersControl.Overlay checked name="Prévision de propagation">
            <LayerGroup>
              {withGrid.map((f) =>
                forecastCells(grids[f.forecast_id]).map((cell) => (
                  <Rectangle
                    key={`${f.forecast_id}-${cell.key}`}
                    bounds={cell.bounds}
                    pathOptions={{ stroke: false, fillColor: probabilityColor(cell.p), fillOpacity: 0.3 + 0.45 * cell.p }}
                  >
                    <Tooltip sticky>
                      {f.fire_event_id} · prévision pour le {f.issued_for} · p = {cell.p.toFixed(2).replace('.', ',')}
                      <br />
                      Modèle {f.model}
                    </Tooltip>
                  </Rectangle>
                )),
              )}
            </LayerGroup>
          </LayersControl.Overlay>
          <LayersControl.Overlay checked name="Caméras et champs de vision">
            <LayerGroup>
              {cameras.map((camera) => (
                <LayerGroup key={camera.camera_id}>
                  <Polygon
                    positions={fieldOfView(camera)}
                    pathOptions={{ color: cameraColor, weight: 1, fillOpacity: 0.06, opacity: 0.6 }}
                    interactive={false}
                  />
                  <CircleMarker
                    center={[camera.lat, camera.lon]}
                    radius={5}
                    pathOptions={{ color: '#fff', weight: 2, fillColor: cameraColor, fillOpacity: 1 }}
                  >
                    <Tooltip>
                      Caméra {camera.camera_id} · cap {camera.heading_deg}° · champ {camera.hfov_deg}°
                    </Tooltip>
                  </CircleMarker>
                </LayerGroup>
              ))}
            </LayerGroup>
          </LayersControl.Overlay>
          <LayersControl.Overlay checked name="Alertes">
            <LayerGroup>
              {located.map((a) => {
                const camera = cameraById[a.camera_id];
                const target =
                  camera && a.bearing_deg != null
                    ? a.location.method === 'DEM_RAY'
                      ? [a.location.lat, a.location.lon]
                      : destination(camera.lat, camera.lon, a.bearing_deg, RAY_LENGTH_M)
                    : null;
                const color = STATUS_COLORS[a.status] ?? STATUS_COLORS.DISMISSED;
                return (
                  <LayerGroup key={a.alert_id}>
                    <Circle
                      center={[a.location.lat, a.location.lon]}
                      radius={a.location.uncertainty_m}
                      pathOptions={{ color, weight: 1.5, fillOpacity: 0.08, dashArray: '4 4' }}
                      interactive={false}
                    />
                    {target && (
                      <Polyline
                        positions={[[camera.lat, camera.lon], target]}
                        pathOptions={{ color, weight: 2, dashArray: '6 6' }}
                        interactive={false}
                      />
                    )}
                    <Marker
                      position={[a.location.lat, a.location.lon]}
                      icon={alertIcon(a, Boolean(newIds[a.alert_id]), a.alert_id === selectedId)}
                      eventHandlers={{ click: () => onSelect(a.alert_id) }}
                      keyboard={false}
                    >
                      <Tooltip>
                        {a.camera_id} · {Math.round(a.confidence * 100)} % · {STATUS_LABELS[a.status]}
                      </Tooltip>
                    </Marker>
                  </LayerGroup>
                );
              })}
            </LayerGroup>
          </LayersControl.Overlay>
        </LayersControl>
        {children}
      </MapContainer>
      {showLegend && (
        <div className="map-legend">
          {caption && <div className="map-scenario">{caption}</div>}
          <ul className="legend-statuses" aria-label="Légende de la carte">
            {STATUS_LEGEND.map(([label, color]) => (
              <li key={label}>
                <span className="legend-swatch round" style={{ background: color }} /> {label}
              </li>
            ))}
            <li>
              <span className="legend-swatch round" style={{ background: cameraColor }} /> Caméra
            </li>
          </ul>
          {withGrid.length > 0 ? (
            <>
              <div className="small muted">Probabilité de feu le lendemain</div>
              <ProbabilityLegend />
            </>
          ) : (
            <div className="small muted">Aucune couche de prévision disponible</div>
          )}
        </div>
      )}
    </>
  );
}
