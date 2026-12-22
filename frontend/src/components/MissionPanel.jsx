// Field mission of a confirmed alert: secure link + QR code for the field team, live status.
import { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Copy, QrCode, Truck } from 'lucide-react';
import { useMissions } from '../state/missions.jsx';
import { MISSION_STEPS, isLocalOrigin, missionLabel, missionStep } from '../utils/missions.js';
import { missionUrl, publicBaseUrl } from '../utils/network.js';

// Address the phone opens: VITE_PUBLIC_URL (e.g. http://<pc-ip>:5173), else this page's origin.
const PUBLIC_BASE = publicBaseUrl(import.meta.env.VITE_PUBLIC_URL);
import { formatDateTime } from '../utils/platform.js';
import { useToast } from './Toasts.jsx';
import { Modal, Notice } from './ui.jsx';

export function MissionProgress({ status }) {
  const step = missionStep(status);
  return (
    <ol className="mission-steps" aria-label={`Statut : ${missionLabel(status)}`}>
      {MISSION_STEPS.map((s, i) => (
        <li key={s.status} className={i < step ? 'done' : i === step ? 'current' : ''}>
          <span className="dot" aria-hidden="true" />
          {s.short}
        </li>
      ))}
    </ol>
  );
}

function LinkModal({ created, onClose }) {
  const [qr, setQr] = useState(null);
  const toast = useToast();
  const url = missionUrl(created.path, PUBLIC_BASE);
  useEffect(() => {
    QRCode.toDataURL(url, { margin: 1, width: 240, errorCorrectionLevel: 'M' }).then(setQr);
  }, [url]);
  const copy = () =>
    navigator.clipboard
      ?.writeText(url)
      .then(() => toast({ tone: 'success', title: 'Lien copié' }))
      .catch(() => toast({ tone: 'error', title: 'Copie impossible', description: url }));
  return (
    <Modal title="Lien de mission terrain" onClose={onClose}>
      <div className="mission-link">
        {qr ? <img src={qr} alt="QR code du lien de mission" width={240} height={240} /> : <div className="qr-placeholder" />}
        <div>
          <p className="small">
            À scanner par l'équipe terrain : page mobile sans compte, valable{' '}
            <strong>jusqu'au {formatDateTime(created.mission.expires_at)}</strong>.
          </p>
          <code className="mission-url">{url}</code>
          <div className="actions">
            <button type="button" className="btn btn-sm" onClick={copy}>
              <Copy size={15} aria-hidden="true" /> Copier le lien
            </button>
          </div>
          {isLocalOrigin(PUBLIC_BASE) && (
            <Notice kind="warning">
              Adresse locale : un téléphone ne peut pas l'ouvrir. Lancez Saher avec VITE_PUBLIC_URL
              (adresse réseau de ce PC, voir docs/demo.md) puis recréez le lien.
            </Notice>
          )}
          <p className="muted small">
            Le lien n'est montré qu'une fois : seule son empreinte est gardée en base.
          </p>
        </div>
      </div>
    </Modal>
  );
}

export default function MissionPanel({ alert }) {
  const { missions, error, create } = useMissions();
  const [created, setCreated] = useState(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const mine = missions.filter((m) => m.alert_id === alert.alert_id);
  const confirmed = alert.status === 'CONFIRMED';

  const start = async () => {
    setBusy(true);
    try {
      setCreated(await create(alert.alert_id));
    } catch (e) {
      toast({ tone: 'error', title: 'Mission non créée', description: e.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card" data-tour="mission">
      <h2>
        <Truck size={18} aria-hidden="true" /> Mission terrain
      </h2>
      {error ? (
        <p className="muted small">{error}</p>
      ) : !confirmed ? (
        <p className="muted small">Une mission se lance après confirmation de l'alerte.</p>
      ) : (
        <>
          {mine.length === 0 && <p className="muted small">Aucune mission pour cette alerte.</p>}
          {mine.map((m) => (
            <div key={m.id} className="mission-row">
              <MissionProgress status={m.status} />
              <div className="muted small">
                Créée par {m.created_by} le {formatDateTime(m.created_at)} · mise à jour {formatDateTime(m.updated_at)}
              </div>
            </div>
          ))}
          <button type="button" className="btn btn-primary" onClick={start} disabled={busy}>
            <QrCode size={16} aria-hidden="true" /> {mine.length ? 'Nouveau lien de mission' : 'Envoyer une équipe (lien + QR)'}
          </button>
        </>
      )}
      {created && <LinkModal created={created} onClose={() => setCreated(null)} />}
    </div>
  );
}
