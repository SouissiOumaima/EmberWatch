// Mobile page of a field mission, opened from the QR code: no account, only the expiring token.
// Map, position, evidence frames, Google Maps itinerary and the three status buttons, which
// update the control room live (WebSocket) and the audit log. Installable as an app (PWA).
import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { CheckCircle2, Flag, MapPin, Moon, Navigation, Sun, Truck } from 'lucide-react';
import {
  getEvidenceBox,
  getFieldMission,
  getTriangulation,
  setFieldStatus,
  subscribePlatform,
} from '../api/client.js';
import { SaherMark } from '../components/brand/SaherLogo.jsx';
import EvidenceViewer from '../components/Evidence.jsx';
import LiveMap from '../components/LiveMap.jsx';
import { MissionProgress } from '../components/MissionPanel.jsx';
import { Loading, Notice } from '../components/ui.jsx';
import { readStored, usePrefs, writeStored } from '../state/session.jsx';
import { describeLocation, formatLatLon } from '../utils/alertDisplay.js';
import { canMoveTo, itineraryUrl, missionLabel } from '../utils/missions.js';
import { formatDateTime } from '../utils/platform.js';

const TEAM_KEY = 'saher.field.team';
const ACTIONS = [
  { status: 'en_route', label: 'En route', icon: Truck },
  { status: 'on_site', label: 'Sur place', icon: Flag },
  { status: 'contained', label: 'Maîtrisé', icon: CheckCircle2 },
];

// Install the field page as an app that opens on this mission (manifest made for this URL).
function useFieldPwa() {
  useEffect(() => {
    const here = window.location.href;
    const origin = window.location.origin;
    const manifest = {
      name: 'Saher – mission terrain',
      short_name: 'Saher terrain',
      start_url: here,
      scope: `${origin}/terrain/`,
      display: 'standalone',
      background_color: '#0b1730',
      theme_color: '#c40012',
      icons: [
        { src: `${origin}/icons/saher-192.png`, sizes: '192x192', type: 'image/png' },
        { src: `${origin}/icons/saher-512.png`, sizes: '512x512', type: 'image/png' },
      ],
    };
    const link = document.querySelector('link[rel="manifest"]');
    const previous = link?.getAttribute('href');
    const url = URL.createObjectURL(new Blob([JSON.stringify(manifest)], { type: 'application/manifest+json' }));
    link?.setAttribute('href', url);
    navigator.serviceWorker?.register('/sw.js').catch(() => {});
    return () => {
      if (previous) link?.setAttribute('href', previous);
      URL.revokeObjectURL(url);
    };
  }, []);
}

export default function Field() {
  const { token } = useParams();
  const { theme, toggleTheme } = usePrefs();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [tri, setTri] = useState(null);
  const [box, setBox] = useState(null);
  const [index, setIndex] = useState(0);
  const [team, setTeam] = useState(() => readStored(TEAM_KEY, ''));
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState('');
  useFieldPwa();

  const load = useCallback(
    () =>
      getFieldMission(token)
        .then((d) => {
          setData(d);
          setIndex(Math.max((d.alert?.evidence_frames?.length ?? 1) - 1, 0));
          return d;
        })
        .catch((e) => setError(e.status === 404 ? 'Lien de mission invalide ou expiré.' : e.message)),
    [token],
  );

  useEffect(() => {
    load().then((d) => {
      if (!d?.alert) return;
      getTriangulation(d.alert.alert_id).then(setTri).catch(() => {});
      getEvidenceBox(d.alert.alert_id).then(setBox).catch(() => {});
    });
  }, [load]);

  // another phone of the same mission moved the status: follow it
  useEffect(
    () =>
      subscribePlatform((event) => {
        if (event?.type === 'mission' && event.mission.id === data?.mission?.id) {
          setData((d) => (d ? { ...d, mission: event.mission } : d));
        }
      }),
    [data?.mission?.id],
  );

  const update = async (status) => {
    setBusy(true);
    setSent('');
    try {
      const by = team.trim() || 'équipe terrain';
      writeStored(TEAM_KEY, team.trim());
      const mission = await setFieldStatus(token, status, by);
      setData((d) => ({ ...d, mission }));
      setSent(`Statut envoyé à la salle : ${missionLabel(status).toLowerCase()}.`);
      navigator.vibrate?.(80);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const header = (
    <header className="field-top">
      <span className="brand">
        <SaherMark size={28} className="brand-svg" />
        <span className="brand-name">Saher</span>
        <span className="muted small">· mission terrain</span>
      </span>
      <button
        type="button"
        className="icon-btn"
        onClick={toggleTheme}
        aria-label={theme === 'dark' ? 'Passer en mode clair' : 'Passer en mode sombre'}
      >
        {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
      </button>
    </header>
  );

  if (error && !data) {
    return (
      <div className="field-page">
        {header}
        <h1 className="sr-only">Mission terrain</h1>
        <Notice kind="error">{error}</Notice>
        <p className="muted small">Demandez un nouveau lien à la salle de veille.</p>
      </div>
    );
  }
  if (!data) {
    return (
      <div className="field-page">
        {header}
        <h1 className="sr-only">Mission terrain</h1>
        <Loading variant="spinner" label="Chargement de la mission…" />
      </div>
    );
  }

  const { mission, alert, camera } = data;
  const triangulated = tri?.method === 'triangulation';
  const target = triangulated
    ? { lat: tri.lat, lon: tri.lon }
    : alert?.location
      ? { lat: alert.location.lat, lon: alert.location.lon }
      : null;
  const loc = describeLocation(alert?.location);
  const expired = new Date(mission.expires_at) < new Date();

  return (
    <div className="field-page">
      {header}
      <section className="card field-status" aria-live="polite">
        <h1>{missionLabel(mission.status)}</h1>
        <MissionProgress status={mission.status} />
        <p className="muted small">
          Caméra {alert?.camera_id} · alerte confirmée · lien valable jusqu'au {formatDateTime(mission.expires_at)}
        </p>
      </section>

      <section className="card">
        <h2>
          <MapPin size={18} aria-hidden="true" /> Position estimée
        </h2>
        {target ? (
          <>
            <p className="field-coords">
              {formatLatLon(target.lat, target.lon, 5)}
            </p>
            <p className="muted small">
              {triangulated
                ? `Triangulée avec ${tri.with_camera} : ellipse de ${(tri.semi_major_m / 1000).toFixed(1).replace('.', ',')} km × ${(tri.semi_minor_m / 1000).toFixed(1).replace('.', ',')} km.`
                : `${loc.text} ${loc.uncertainty} · ${loc.method}. Cherchez la fumée dans la direction de la caméra.`}
            </p>
            <a className="btn btn-primary btn-lg btn-block" href={itineraryUrl(target.lat, target.lon)} target="_blank" rel="noreferrer">
              <Navigation size={18} aria-hidden="true" /> Itinéraire (Google Maps)
            </a>
          </>
        ) : (
          <p className="muted">Position non disponible pour cette alerte.</p>
        )}
        <div className="field-map">
          <LiveMap alerts={alert ? [alert] : []} cameras={camera ? [camera] : []} showLegend={false} />
        </div>
      </section>

      <section className="card">
        <h2>Mettre à jour le statut</h2>
        <div className="field">
          <label htmlFor="team">Nom de l'équipe</label>
          <input id="team" value={team} onChange={(e) => setTeam(e.target.value)} maxLength={60} placeholder="Ex. Équipe Aïn Draham 2" />
        </div>
        <div className="field-actions">
          {ACTIONS.map(({ status, label, icon: Icon }) => (
            <button
              key={status}
              type="button"
              className={`btn btn-lg${status === 'contained' ? ' btn-success' : ''}`}
              disabled={busy || expired || !canMoveTo(mission.status, status)}
              onClick={() => update(status)}
            >
              <Icon size={18} aria-hidden="true" /> {label}
            </button>
          ))}
        </div>
        {sent && <Notice kind="success">{sent}</Notice>}
        {error && <Notice kind="error">{error}</Notice>}
        {expired && <Notice kind="warning">Lien expiré : demandez-en un nouveau à la salle.</Notice>}
      </section>

      {alert?.evidence_frames?.length > 0 && (
        <section className="card">
          <h2>Images de preuve</h2>
          <EvidenceViewer frames={alert.evidence_frames} box={box} index={index} onIndex={setIndex} />
          <p className="muted small">
            Images servies par le serveur de preuves : sur téléphone, elles demandent l'adresse
            réseau de ce serveur.
          </p>
        </section>
      )}
    </div>
  );
}
