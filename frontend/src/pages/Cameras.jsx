import { useMemo, useState } from 'react';
import { Pencil, Plus, SearchX } from 'lucide-react';
import { saveCamera } from '../api/client.js';
import LiveMap from '../components/LiveMap.jsx';
import { useToast } from '../components/Toasts.jsx';
import { EmptyState, Loading, Modal, Notice, PageHeader } from '../components/ui.jsx';
import { useLive } from '../state/live.jsx';
import { useSession } from '../state/session.jsx';
import { formatDateTime } from '../utils/platform.js';

const FIELDS = [
  ['camera_id', 'Identifiant', 'text'],
  ['viewpoint', 'Point de vue (site-direction)', 'text'],
  ['lat', 'Latitude (°)', 'number'],
  ['lon', 'Longitude (°)', 'number'],
  ['height_m', 'Altitude (m)', 'number'],
  ['heading_deg', 'Cap du centre de l’image (°)', 'number'],
  ['hfov_deg', 'Champ horizontal (°)', 'number'],
  ['vfov_deg', 'Champ vertical (°)', 'number'],
  ['image_width', 'Largeur de l’image (px)', 'number'],
  ['image_height', 'Hauteur de l’image (px)', 'number'],
];

const PAGE = 25; // rows shown at first, then 25 more per click

const NEW_CAMERA = {
  camera_id: '',
  viewpoint: '',
  lat: '',
  lon: '',
  height_m: '',
  heading_deg: '',
  hfov_deg: '',
  vfov_deg: '',
  image_width: 3072,
  image_height: 2048,
};

function CameraForm({ initial, isNew, onClose, onSaved }) {
  const [values, setValues] = useState(() => ({ ...NEW_CAMERA, ...initial }));
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const camera = { ...initial };
    FIELDS.forEach(([key, , type]) => {
      const v = values[key];
      camera[key] = type === 'number' ? Number(v) : v === '' ? null : v;
    });
    try {
      await saveCamera(camera, isNew);
      onSaved();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };
  return (
    <Modal title={isNew ? 'Ajouter une caméra' : `Modifier ${initial.camera_id}`} onClose={onClose}>
      <p className="muted small">
        La modification est gardée en mémoire par l'API (le fichier des caméras I5 n'est pas modifié)
        et disparaît au redémarrage du serveur.
      </p>
      {error && <Notice kind="error">{error}</Notice>}
      <form onSubmit={submit}>
        <div className="cols-2" style={{ gap: '0 0.8rem' }}>
          {FIELDS.map(([key, label, type]) => (
            <div className="field" key={key}>
              <label htmlFor={`cam-${key}`}>{label}</label>
              <input
                id={`cam-${key}`}
                type={type}
                step="any"
                required={key !== 'viewpoint'}
                disabled={key === 'camera_id' && !isNew}
                value={values[key] ?? ''}
                onChange={(e) => setValues((v) => ({ ...v, [key]: e.target.value }))}
              />
            </div>
          ))}
        </div>
        <div className="actions">
          <button type="submit" className="btn btn-primary" disabled={busy}>
            Enregistrer
          </button>
          <button type="button" className="btn" onClick={onClose}>
            Annuler
          </button>
        </div>
      </form>
    </Modal>
  );
}

export default function Cameras() {
  const { cameras, alerts, loading, reloadCameras } = useLive();
  const { isAdmin } = useSession();
  const [query, setQuery] = useState('');
  const [shown, setShown] = useState(PAGE);
  const [editing, setEditing] = useState(null); // { camera, isNew }
  const toast = useToast();
  const lastAlert = useMemo(() => {
    const last = {};
    alerts.forEach((a) => {
      if (!last[a.camera_id] || a.t_first_detection > last[a.camera_id].t_first_detection) last[a.camera_id] = a;
    });
    return last;
  }, [alerts]);
  const rows = cameras.filter((c) =>
    `${c.camera_id} ${c.viewpoint ?? ''}`.toLowerCase().includes(query.trim().toLowerCase()),
  );

  if (loading) return <Loading />;

  return (
    <>
      <PageHeader title="Caméras" subtitle={`${cameras.length} caméras de tour (liste des caméras du projet, membre 3)`}>
        {isAdmin && (
          <button type="button" className="btn btn-primary" onClick={() => setEditing({ camera: {}, isNew: true })}>
            <Plus size={16} aria-hidden="true" /> Ajouter une caméra
          </button>
        )}
      </PageHeader>
      <Notice>
        État en ligne et dernière image : le prototype ne reçoit pas encore de signal de vie des
        caméras. La colonne « Dernière alerte » vient des alertes reçues.
      </Notice>
      <div className="card map-card" style={{ minHeight: 380 }}>
        <LiveMap
          alerts={alerts}
          cameras={rows}
          points={rows.length ? rows.map((c) => [c.lat, c.lon]) : null}
          showLegend={false}
        />
      </div>
      <div className="card toolbar">
        <div className="field" style={{ flex: '1 1 260px' }}>
          <label htmlFor="cam-q">Recherche</label>
          <input id="cam-q" type="search" placeholder="Identifiant ou point de vue" value={query} onChange={(e) => {
            setQuery(e.target.value);
            setShown(PAGE);
          }} />
        </div>
      </div>
      {rows.length === 0 ? (
        <div className="card">
          <EmptyState icon={SearchX} title="Aucune caméra ne correspond" />
        </div>
      ) : (
        <div className="table-wrap">
          <table className="cards-on-mobile">
            <thead>
              <tr>
                <th>Caméra</th>
                <th>Position</th>
                <th>Cap · champ</th>
                <th>Image</th>
                <th>État</th>
                <th>Dernière alerte</th>
                {isAdmin && (
                  <th>
                    <span className="sr-only">Actions</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, shown).map((c) => (
                <tr key={c.camera_id}>
                  <td data-label="Caméra">
                    <strong>{c.camera_id}</strong>
                    <div className="muted small">{c.viewpoint ?? '—'}</div>
                  </td>
                  <td className="small" data-label="Position">
                    {c.lat.toFixed(4)}, {c.lon.toFixed(4)} · {Math.round(c.height_m)} m
                  </td>
                  <td className="small" data-label="Cap · champ">
                    {String(c.heading_deg).replace('.', ',')}° · {String(c.hfov_deg).replace('.', ',')}°{c.orientation_uncertain ? ' (cap incertain)' : ''}
                  </td>
                  <td className="small" data-label="Image">
                    {c.image_width} × {c.image_height}
                  </td>
                  <td data-label="État">
                    <span className="badge badge-dismissed" title="Aucun signal de vie remonté par le prototype">
                      Non remonté
                    </span>
                  </td>
                  <td className="small" data-label="Dernière alerte">{lastAlert[c.camera_id] ? formatDateTime(lastAlert[c.camera_id].t_first_detection) : '—'}</td>
                  {isAdmin && (
                    <td data-label="">
                      <button type="button" className="btn btn-sm" onClick={() => setEditing({ camera: c, isNew: false })}>
                        <Pencil size={14} aria-hidden="true" /> Modifier
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > shown && (
        <div className="actions" style={{ justifyContent: 'center' }}>
          <span className="muted small" style={{ alignSelf: 'center' }}>
            {shown} caméras affichées sur {rows.length}
          </span>
          <button type="button" className="btn" onClick={() => setShown((n) => n + PAGE)}>
            Afficher 25 de plus
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => setShown(rows.length)}>
            Tout afficher
          </button>
        </div>
      )}
      {editing && (
        <CameraForm
          initial={editing.camera}
          isNew={editing.isNew}
          onClose={() => setEditing(null)}
          onSaved={() => {
            toast({
              tone: 'success',
              title: editing.isNew ? 'Caméra ajoutée' : 'Caméra modifiée',
              description: 'Enregistrée en mémoire jusqu’au redémarrage de l’API.',
            });
            setEditing(null);
            reloadCameras();
          }}
        />
      )}
    </>
  );
}
