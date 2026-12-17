import { MapContainer, Rectangle, TileLayer, Tooltip } from 'react-leaflet';
import { BASEMAPS } from '../components/LiveMap.jsx';
import { Notice, PageHeader } from '../components/ui.jsx';
import { usePrefs } from '../state/session.jsx';
import melloulaFigure from '../../../docs/rapport/figures/melloula_tabarka_jours.png';
import elKribFigure from '../../../docs/rapport/figures/el_krib_siliana_cumul.png';
import terrainFigure from '../../../docs/rapport/figures/terrain_occupation_sol.png';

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

function TunisiaMap() {
  const { theme } = usePrefs();
  const base = theme === 'dark' ? BASEMAPS.dark : BASEMAPS.light;
  return (
    <MapContainer
      bounds={[
        [36.2, 8.35],
        [37.25, 9.75],
      ]}
      className="map"
      scrollWheelZoom={false}
      style={{ minHeight: 420 }}
    >
      <TileLayer url={base.url} attribution={base.attribution} maxNativeZoom={16} />
      {ZONES.map((z) => (
        <Rectangle
          key={z.name}
          bounds={[
            [z.box[1], z.box[0]],
            [z.box[3], z.box[2]],
          ]}
          pathOptions={{ color: '#c40012', weight: 2, fillOpacity: 0.12 }}
        >
          <Tooltip permanent direction="top">
            {z.name.split(' (')[0]}
          </Tooltip>
        </Rectangle>
      ))}
    </MapContainer>
  );
}

export default function Tunisia() {
  return (
    <>
      <PageHeader
        title="Tunisie"
        subtitle="Étude de cas des incendies de juillet 2023 dans le nord-ouest, et feuille de route du déploiement."
      />
      <Notice kind="warning">
        Étude <strong>qualitative</strong> : aucun modèle d'EmberWatch n'a encore tourné sur des données
        tunisiennes (les produits VIIRS nécessaires n'ont pas été téléchargés). Les cartes ci-dessous
        montrent les détections satellite NASA FIRMS (VIIRS, 375 m) analysées par Oumaima Souissi.
      </Notice>
      <div className="cols-2">
        <div className="card map-card" style={{ minHeight: 420 }}>
          <TunisiaMap />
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
