// Admin – coverage map: union of the camera cones of the I5 file, with a range parameter, and
// the cells that no camera sees.
import { useMemo, useState } from 'react';
import { MapContainer, Polygon, Rectangle, TileLayer } from 'react-leaflet';
import { BASEMAPS, fieldOfView } from '../components/LiveMap.jsx';
import { EmptyState, Loading, Notice, PageHeader } from '../components/ui.jsx';
import { useLive } from '../state/live.jsx';
import { usePrefs } from '../state/session.jsx';
import { DEFAULT_RANGE_KM, camerasBounds, coverageGrid } from '../utils/coverage.js';
import MapFocus from '../components/MapFocus.jsx';
import BasemapStatus from '../components/BasemapStatus.jsx';

const CELLS = 40;

export default function Coverage() {
  const { cameras, loading } = useLive();
  const { theme } = usePrefs();
  const [rangeKm, setRangeKm] = useState(DEFAULT_RANGE_KM);
  const range = rangeKm * 1000;
  const bounds = useMemo(() => camerasBounds(cameras, range), [cameras, range]);
  const grid = useMemo(() => (bounds ? coverageGrid(cameras, bounds, range, CELLS) : null), [cameras, bounds, range]);
  const base = theme === 'dark' ? BASEMAPS.dark : BASEMAPS.light;
  const cone = theme === 'dark' ? '#5cc08d' : '#1f5f3f';

  if (loading) return <Loading />;
  const header = (
    <PageHeader
      title="Carte de couverture"
      subtitle="Union des champs de vision des caméras du projet, pour une portée donnée."
    />
  );
  if (!cameras.length) {
    return (
      <>
        {header}
        <EmptyState title="Aucune caméra">La liste des caméras n'est pas chargée : vérifiez que l'API répond.</EmptyState>
      </>
    );
  }

  return (
    <>
      {header}
      <div className="card coverage-controls">
        <label htmlFor="range">
          Portée de détection : <strong>{rangeKm} km</strong>
        </label>
        <input
          id="range"
          type="range"
          min={5}
          max={50}
          step={1}
          value={rangeKm}
          onChange={(e) => setRangeKm(Number(e.target.value))}
        />
        <p className="small">
          <strong>{Math.round(grid.share * 100)} %</strong> du rectangle englobant les {cameras.length} caméras
          est vu par au moins une caméra ; {Math.round((1 - grid.share) * 100)} % ne l'est pas (cases grisées).
        </p>
        <p className="muted small">
          Portée par défaut {DEFAULT_RANGE_KM} km : hypothèse de travail, FIgLib ne donne pas de portée
          mesurée. Le rectangle inclut la mer et les zones sans forêt ; le relief qui masque la vue
          n'est pas pris en compte.
        </p>
      </div>
      <div className="card map-card coverage-map">
        <MapContainer bounds={bounds} className="map" scrollWheelZoom preferCanvas>
          <TileLayer url={base.url} attribution={base.attribution} maxNativeZoom={base.maxNativeZoom} maxZoom={18} />
          <MapFocus />
        <BasemapStatus />
          {grid.cells
            .filter((c) => !c.covered)
            .map((c) => (
              <Rectangle
                key={c.key}
                bounds={c.bounds}
                pathOptions={{ stroke: false, fillColor: theme === 'dark' ? '#a3b4d0' : '#5b6660', fillOpacity: 0.28 }}
                interactive={false}
              />
            ))}
          {cameras.map((c) => (
            <Polygon
              key={c.camera_id}
              positions={fieldOfView(c, range)}
              pathOptions={{ color: cone, weight: 1, opacity: 0.5, fillColor: cone, fillOpacity: 0.12 }}
              interactive={false}
            />
          ))}
        </MapContainer>
        <div className="map-legend">
          <ul className="legend-statuses">
            <li>
              <span className="legend-swatch" style={{ background: cone, opacity: 0.6 }} /> Champ de vision
            </li>
            <li>
              <span className="legend-swatch" style={{ background: theme === 'dark' ? '#a3b4d0' : '#5b6660', opacity: 0.5 }} /> Non couvert
            </li>
          </ul>
        </div>
      </div>
      <Notice kind="info">
        Pour la Tunisie, la page « Tunisie » permet de placer une tour virtuelle (simulation).
      </Notice>
    </>
  );
}
