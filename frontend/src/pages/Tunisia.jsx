import { useMemo, useState } from 'react';
import { Circle, CircleMarker, MapContainer, Rectangle, TileLayer, Tooltip, useMapEvents } from 'react-leaflet';
import { FlaskConical, Trash2 } from 'lucide-react';
import { BASEMAPS } from '../components/LiveMap.jsx';
import { Notice, PageHeader } from '../components/ui.jsx';
import { usePrefs } from '../state/session.jsx';
import { DEFAULT_RANGE_KM, coverageGrid } from '../utils/coverage.js';
import melloulaFigure from '../../../docs/rapport/figures/melloula_tabarka_jours.png';
import elKribFigure from '../../../docs/rapport/figures/el_krib_siliana_cumul.png';
import terrainFigure from '../../../docs/rapport/figures/terrain_occupation_sol.png';
import MapFocus from '../components/MapFocus.jsx';
import { SIMULATED_CAMERAS_BADGE, SIMULATED_CAMERAS_NOTICE } from '../utils/simulation.js';
import BasemapStatus from '../components/BasemapStatus.jsx';

// Zones of the case study: the "keep" boxes of scripts/forecasting/tunisia_case_study.py
// (west, south, east, north), i.e. where the VIIRS detections of each fire were kept.
const ZONES = [
  {
    name: 'Melloula / Tabarka (gouvernorat de Jendouba)',
    box: [8.55, 36.85, 9.15, 37.1],
    text: 'Foyer principal : 208 détections VIIRS, du 19 au 26 juillet 2023 ; environ 450 ha de pin maritime selon les sources officielles.',
  },
  {
    name: 'El Krib (gouvernorat de Siliana)',
    box: [8.85, 36.35, 9.15, 36.55],
    text: 'Un seul foyer : 110 détections VIIRS, les 25 et 26 juillet 2023.',
  },
];

const ROADMAP = [
  ['Données locales', "Constituer, avec les services forestiers, un jeu d'images de caméras tunisiennes recueillies avec autorisation (perspective du cahier des charges)."],
  ['Données de prévision', "Télécharger les produits VIIRS de réflectance et de végétation (VNP09GA, VNP13A1), puis la météo ERA5, pour faire tourner la prévision sur la Tunisie (étape suivante de l'étude de cas)."],
  ['Validation', 'Mesurer sur ces images locales la détection et les fausses alarmes par caméra-jour, avant tout usage opérationnel.'],
  ['Pilote', 'Quelques caméras de tour sur une zone forestière du nord-ouest, avec des opérateurs formés à la confirmation des alertes.'],
  ['Extension', "Élargir le réseau selon les résultats du pilote, en gardant la décision finale à l'opérateur."],
];

function PlaceTower({ enabled, onPlace }) {
  useMapEvents({
    click: (e) => enabled && onPlace({ lat: e.latlng.lat, lon: e.latlng.lng }),
  });
  return null;
}

const zoneBounds = (z) => [
  [z.box[1], z.box[0]],
  [z.box[3], z.box[2]],
];

// Share of each case-study zone seen by the virtual towers (360° each, same range).
export function zoneCoverage(towers, rangeM) {
  const cams = towers.map((t) => ({ ...t, heading_deg: 0, hfov_deg: 360 }));
  return ZONES.map((z) => ({ name: z.name, share: coverageGrid(cams, zoneBounds(z), rangeM, 24).share }));
}

function TunisiaMap({ towers, onPlace, placing, rangeM }) {
  const { theme } = usePrefs();
  const base = theme === 'dark' ? BASEMAPS.dark : BASEMAPS.light;
  return (
    <MapContainer
      bounds={[
        [36.2, 8.35],
        [37.25, 9.75],
      ]}
      className={`map${placing ? ' placing' : ''}`}
      scrollWheelZoom={false}
      style={{ minHeight: 420 }}
    >
      <TileLayer url={base.url} attribution={base.attribution} maxNativeZoom={16} />
      <MapFocus />
        <BasemapStatus />
      <PlaceTower enabled={placing} onPlace={onPlace} />
      {ZONES.map((z) => (
        <Rectangle key={z.name} bounds={zoneBounds(z)} pathOptions={{ color: '#c40012', weight: 2, fillOpacity: 0.12 }}>
          <Tooltip permanent direction="top">
            {z.name.split(' (')[0]}
          </Tooltip>
        </Rectangle>
      ))}
      {towers.map((t, i) => (
        <Circle
          key={`${t.lat}-${t.lon}`}
          center={[t.lat, t.lon]}
          radius={rangeM}
          pathOptions={{ color: '#1d4f91', weight: 1.5, dashArray: '6 6', fillOpacity: 0.08 }}
          interactive={false}
        >
          <CircleMarker center={[t.lat, t.lon]} radius={6} pathOptions={{ color: '#fff', weight: 2, fillColor: '#1d4f91', fillOpacity: 1 }}>
            <Tooltip>Tour virtuelle {i + 1} (simulation)</Tooltip>
          </CircleMarker>
        </Circle>
      ))}
    </MapContainer>
  );
}

function VirtualTowers({ towers, setTowers, placing, setPlacing, rangeKm, setRangeKm }) {
  const shares = useMemo(() => zoneCoverage(towers, rangeKm * 1000), [towers, rangeKm]);
  return (
    <div className="card simulation">
      <h2>
        <FlaskConical size={18} aria-hidden="true" /> Tour virtuelle <span className="badge badge-info">Simulation</span>
      </h2>
      <p className="small">
        Placez des tours sur la carte pour voir quelle part des deux zones étudiées elles verraient
        (tour à 360°, portée réglable, relief ignoré). Aucune caméra réelle n'existe encore en Tunisie.
      </p>
      <div className="actions">
        <button type="button" className={`btn${placing ? ' btn-primary' : ''}`} onClick={() => setPlacing((p) => !p)} aria-pressed={placing}>
          {placing ? 'Cliquez sur la carte…' : 'Placer une tour virtuelle'}
        </button>
        {towers.length > 0 && (
          <button type="button" className="btn btn-ghost" onClick={() => setTowers([])}>
            <Trash2 size={16} aria-hidden="true" /> Tout retirer
          </button>
        )}
      </div>
      <div className="field" style={{ marginTop: '0.6rem' }}>
        <label htmlFor="tower-range">
          Portée : <strong>{rangeKm} km</strong> <span className="muted small">(défaut {DEFAULT_RANGE_KM} km, hypothèse)</span>
        </label>
        <input id="tower-range" type="range" min={5} max={40} value={rangeKm} onChange={(e) => setRangeKm(Number(e.target.value))} />
      </div>
      {towers.length === 0 ? (
        <p className="muted small">Aucune tour placée.</p>
      ) : (
        <ul className="small">
          {shares.map((z) => (
            <li key={z.name}>
              {z.name.split(' (')[0]} : <strong>{Math.round(z.share * 100)} %</strong> de la zone vue (simulation)
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function Tunisia() {
  const [towers, setTowers] = useState([]);
  const [placing, setPlacing] = useState(false);
  const [rangeKm, setRangeKm] = useState(DEFAULT_RANGE_KM);
  return (
    <>
      <PageHeader
        title="Tunisie"
        subtitle="Étude de cas des incendies de juillet 2023 dans le nord-ouest, et feuille de route du déploiement."
      />
      <Notice kind="info">
        <strong>{SIMULATED_CAMERAS_BADGE}</strong> : {SIMULATED_CAMERAS_NOTICE}
      </Notice>
      <Notice kind="warning">
        Étude <strong>qualitative</strong> : aucun modèle d'EmberWatch n'a encore tourné sur des données
        tunisiennes (les produits VIIRS nécessaires n'ont pas été téléchargés). Les cartes ci-dessous
        montrent les détections satellite NASA FIRMS (VIIRS, 375 m) analysées par Oumaima Souissi.
      </Notice>
      <div className="cols-2">
        <div className="card map-card" style={{ minHeight: 420 }}>
          <TunisiaMap towers={towers} onPlace={(t) => { setTowers((list) => [...list, t]); setPlacing(false); }} placing={placing} rangeM={rangeKm * 1000} />
        </div>
        <div className="card">
          <h2>Les deux feux étudiés</h2>
          {ZONES.map((z) => (
            <div key={z.name} style={{ marginBottom: '0.9rem' }}>
              <h3>{z.name}</h3>
              <p className="small">{z.text}</p>
            </div>
          ))}
          <p className="muted small">
            Juillet 2023 : canicule sur l'Afrique du Nord, jusqu'à 49 °C relevés dans certaines villes
            tunisiennes. Les rectangles sont les zones où les détections de chaque feu ont été retenues.
            Source : docs/rapport/etude_de_cas.md et scripts/forecasting/tunisia_case_study.py.
          </p>
        </div>
      </div>
      <VirtualTowers towers={towers} setTowers={setTowers} placing={placing} setPlacing={setPlacing} rangeKm={rangeKm} setRangeKm={setRangeKm} />
      <figure className="card" style={{ margin: 0 }}>
        <h2>Melloula, jour par jour</h2>
        <img className="figure" src={melloulaFigure} alt="Carte des détections VIIRS du feu de Melloula, jour par jour, du 19 au 26 juillet 2023" />
        <figcaption className="muted small">Figure d'Oumaima Souissi (étude de cas M6).</figcaption>
      </figure>
      <figure className="card" style={{ margin: 0 }}>
        <h2>El Krib, cumul</h2>
        <img
          className="figure"
          src={elKribFigure}
          style={{ maxWidth: 620, display: 'block', margin: '0 auto' }}
          alt="Carte cumulée des détections VIIRS du feu d'El Krib, 25 et 26 juillet 2023"
        />
        <figcaption className="muted small">Figure d'Oumaima Souissi (étude de cas M6).</figcaption>
      </figure>
      <figure className="card" style={{ margin: 0 }}>
        <h2>Altitude, pente et occupation du sol aux détections</h2>
        <img className="figure" src={terrainFigure} alt="Altitude, pente et occupation du sol (WorldCover) aux détections des deux feux" />
        <figcaption className="muted small">
          Figure d'Oumaima Souissi : relief du Copernicus DEM et occupation du sol ESA WorldCover.
        </figcaption>
      </figure>
      <div className="card">
        <h2>Feuille de route du déploiement (proposition)</h2>
        <ol className="timeline">
          {ROADMAP.map(([title, text], i) => (
            <li key={title}>
              <span className="badge badge-ok" aria-hidden="true">
                {i + 1}
              </span>
              <div>
                <strong>{title}</strong>
                <div className="small muted">{text}</div>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </>
  );
}
