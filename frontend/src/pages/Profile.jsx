// « Mon profil » : photo (recadrage carré, taille limitée), coordonnées, mot de passe.
import { useEffect, useRef, useState } from 'react';
import { Camera, Check, KeyRound, Trash2, UserRound, X } from 'lucide-react';
import {
  USE_MOCKS,
  changePassword,
  getProfile,
  removePhoto,
  saveProfile,
  savePhoto,
} from '../api/client.js';
import Avatar from '../components/Avatar.jsx';
import { useToast } from '../components/Toasts.jsx';
import { Loading, Modal, Notice, PageHeader } from '../components/ui.jsx';
import { useSession } from '../state/session.jsx';
import { isValidEmail, passwordChecks } from '../utils/accounts.js';
import { PHOTO_MAX_BYTES, PHOTO_SIDE, dataUrlBytes, squareCrop } from '../utils/crop.js';
import { formatDateTime } from '../utils/platform.js';

const FILE_MAX_BYTES = 10 * 1024 * 1024; // the picture chosen on disk, before the crop

function PhotoCropper({ image, onCancel, onDone }) {
  const canvas = useRef(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [error, setError] = useState('');
  const drag = useRef(null);

  useEffect(() => {
    const ctx = canvas.current.getContext('2d');
    const { x, y, side } = squareCrop(image.width, image.height, zoom, pan.x, pan.y);
    ctx.clearRect(0, 0, 256, 256);
    ctx.drawImage(image, x, y, side, side, 0, 0, 256, 256);
  }, [image, zoom, pan]);

  const move = (dx, dy) =>
    setPan((p) => ({
      x: Math.max(-1, Math.min(1, p.x + dx)),
      y: Math.max(-1, Math.min(1, p.y + dy)),
    }));

  const finish = () => {
    const out = document.createElement('canvas');
    out.width = PHOTO_SIDE;
    out.height = PHOTO_SIDE;
    const { x, y, side } = squareCrop(image.width, image.height, zoom, pan.x, pan.y);
    out.getContext('2d').drawImage(image, x, y, side, side, 0, 0, PHOTO_SIDE, PHOTO_SIDE);
    let dataUrl = out.toDataURL('image/jpeg', 0.88);
    for (let q = 0.75; dataUrlBytes(dataUrl) > PHOTO_MAX_BYTES && q > 0.3; q -= 0.15) {
      dataUrl = out.toDataURL('image/jpeg', q);
    }
    if (dataUrlBytes(dataUrl) > PHOTO_MAX_BYTES) {
      setError('La photo reste trop lourde (512 Ko au plus) : choisissez une autre image.');
      return;
    }
    onDone(dataUrl);
  };

  return (
    <Modal title="Recadrer la photo" onClose={onCancel}>
      <p className="muted small">
        Glissez l'image ou utilisez les flèches du clavier pour la placer ; le cadre est carré.
      </p>
      <div className="cropper">
        <canvas
          ref={canvas}
          width={256}
          height={256}
          tabIndex={0}
          aria-label="Aperçu du recadrage : flèches pour déplacer"
          onPointerDown={(e) => {
            drag.current = { x: e.clientX, y: e.clientY };
            e.currentTarget.setPointerCapture(e.pointerId);
          }}
          onPointerMove={(e) => {
            if (!drag.current || zoom === 1 && image.width === image.height) return;
            const k = 2 / 256;
            move(-(e.clientX - drag.current.x) * k, -(e.clientY - drag.current.y) * k);
            drag.current = { x: e.clientX, y: e.clientY };
          }}
          onPointerUp={() => {
            drag.current = null;
          }}
          onKeyDown={(e) => {
            const steps = { ArrowLeft: [-0.1, 0], ArrowRight: [0.1, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] };
            if (steps[e.key]) {
              e.preventDefault();
              move(...steps[e.key]);
            }
          }}
        />
      </div>
      <div className="field">
        <label htmlFor="zoom">Zoom</label>
        <input
          id="zoom"
          type="range"
          min="1"
          max="3"
          step="0.05"
          value={zoom}
          onChange={(e) => setZoom(Number(e.target.value))}
        />
      </div>
      {error && <Notice kind="error">{error}</Notice>}
      <div className="actions">
        <button type="button" className="btn btn-primary" onClick={finish}>
          <Check size={16} aria-hidden="true" /> Utiliser cette photo
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          Annuler
        </button>
      </div>
    </Modal>
  );
}

function PhotoCard({ user, onChange }) {
  const toast = useToast();
  const [image, setImage] = useState(null);
  const [busy, setBusy] = useState(false);
  const input = useRef(null);

  const pick = (file) => {
    if (!file) return;
    if (!['image/jpeg', 'image/png'].includes(file.type)) {
      toast({ tone: 'error', title: 'Format refusé', description: 'Choisissez une image JPEG ou PNG.' });
      return;
    }
    if (file.size > FILE_MAX_BYTES) {
      toast({ tone: 'error', title: 'Image trop lourde', description: '10 Mo au plus avant recadrage.' });
      return;
    }
    const img = new Image();
    img.onload = () => setImage(img);
    img.onerror = () => toast({ tone: 'error', title: 'Image illisible' });
    img.src = URL.createObjectURL(file);
  };

  const upload = async (dataUrl) => {
    setImage(null);
    setBusy(true);
    try {
      onChange(await savePhoto(dataUrl));
      toast({ tone: 'success', title: 'Photo enregistrée' });
    } catch (error) {
      toast({ tone: 'error', title: 'Photo non enregistrée', description: error.message });
    } finally {
      setBusy(false);
      if (input.current) input.current.value = '';
    }
  };

  const remove = async () => {
    setBusy(true);
    try {
      onChange(await removePhoto());
      toast({ tone: 'success', title: 'Photo retirée' });
    } catch (error) {
      toast({ tone: 'error', title: 'Échec', description: error.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card profile-photo" aria-labelledby="photo-title">
      <h2 id="photo-title">
        <Camera size={18} aria-hidden="true" /> Photo
      </h2>
      <Avatar user={user} size="xl" />
      <p className="muted small">
        JPEG ou PNG, recadrée en carré. Stockée sur le serveur, hors du dépôt Git.
      </p>
      <div className="actions">
        <label className={`btn${busy ? ' disabled' : ''}`}>
          <Camera size={16} aria-hidden="true" /> {user.has_photo ? 'Changer' : 'Ajouter une photo'}
          <input
            ref={input}
            type="file"
            accept="image/jpeg,image/png"
            className="visually-hidden"
            disabled={busy}
            onChange={(e) => pick(e.target.files?.[0])}
          />
        </label>
        {user.has_photo && (
          <button type="button" className="btn btn-ghost" onClick={remove} disabled={busy}>
            <Trash2 size={16} aria-hidden="true" /> Retirer
          </button>
        )}
      </div>
      {image && <PhotoCropper image={image} onCancel={() => setImage(null)} onDone={upload} />}
    </section>
  );
}

function InfoCard({ user, onChange }) {
  const toast = useToast();
  const [form, setForm] = useState({
    name: user.name ?? '',
    email: user.email ?? '',
    phone: user.phone ?? '',
    organization: user.organization ?? '',
  });
  const [busy, setBusy] = useState(false);
  const emailOk = !form.email.trim() || isValidEmail(form.email);
  const phoneOk = !form.phone.trim() || /^[+\d][\d\s().-]{5,}$/.test(form.phone.trim());
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    if (!form.name.trim() || !emailOk || !phoneOk) return;
    setBusy(true);
    try {
      onChange(await saveProfile(form));
      toast({ tone: 'success', title: 'Profil enregistré' });
    } catch (error) {
      toast({ tone: 'error', title: 'Profil non enregistré', description: error.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card" aria-labelledby="info-title">
      <h2 id="info-title">
        <UserRound size={18} aria-hidden="true" /> Informations
      </h2>
      <form onSubmit={submit} noValidate className="form-grid">
        <div className="field">
          <label htmlFor="p-name">Nom affiché</label>
          <input id="p-name" value={form.name} onChange={set('name')} required maxLength={120} autoComplete="name" />
        </div>
        <div className="field">
          <label htmlFor="p-email">E-mail</label>
          <input
            id="p-email"
            type="email"
            value={form.email}
            onChange={set('email')}
            aria-invalid={!emailOk}
            autoComplete="email"
            maxLength={254}
          />
          {!emailOk && <span className="field-error">Adresse e-mail invalide.</span>}
        </div>
        <div className="field">
          <label htmlFor="p-phone">Téléphone</label>
          <input
            id="p-phone"
            type="tel"
            value={form.phone}
            onChange={set('phone')}
            aria-invalid={!phoneOk}
            autoComplete="tel"
            placeholder="+216 …"
            maxLength={40}
          />
          {!phoneOk && <span className="field-error">Numéro invalide.</span>}
        </div>
        <div className="field">
          <label htmlFor="p-org">Organisation</label>
          <input
            id="p-org"
            value={form.organization}
            onChange={set('organization')}
            placeholder="Ex. Protection civile, Direction générale des forêts"
            maxLength={120}
          />
        </div>
        <div className="actions form-wide">
          <button type="submit" className="btn btn-primary" disabled={busy || !form.name.trim()}>
            <Check size={16} aria-hidden="true" /> Enregistrer
          </button>
        </div>
      </form>
    </section>
  );
}

function PasswordCard() {
  const toast = useToast();
  const [old, setOld] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const checks = passwordChecks(next);
  const valid = old && checks.every((c) => c.ok) && next === again;

  const submit = async (e) => {
    e.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError('');
    try {
      await changePassword(old, next);
      setOld('');
      setNext('');
      setAgain('');
      toast({ tone: 'success', title: 'Mot de passe changé' });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card" aria-labelledby="pw-title">
      <h2 id="pw-title">
        <KeyRound size={18} aria-hidden="true" /> Mot de passe
      </h2>
      <form onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor="pw-old">Mot de passe actuel</label>
          <input id="pw-old" type="password" value={old} onChange={(e) => setOld(e.target.value)} autoComplete="current-password" />
        </div>
        <div className="field">
          <label htmlFor="pw-new">Nouveau mot de passe</label>
          <input
            id="pw-new"
            type="password"
            value={next}
            onChange={(e) => setNext(e.target.value)}
            autoComplete="new-password"
            aria-describedby="pw-rules"
          />
        </div>
        <ul className="rules" id="pw-rules" aria-label="Règles du mot de passe">
          {checks.map((c) => (
            <li key={c.id} className={c.ok ? 'ok' : ''}>
              {c.ok ? <Check size={14} aria-hidden="true" /> : <X size={14} aria-hidden="true" />} {c.label}
            </li>
          ))}
        </ul>
        <div className="field">
          <label htmlFor="pw-again">Confirmer le nouveau mot de passe</label>
          <input
            id="pw-again"
            type="password"
            value={again}
            onChange={(e) => setAgain(e.target.value)}
            autoComplete="new-password"
            aria-invalid={Boolean(again) && again !== next}
          />
          {again && again !== next && <span className="field-error">Les deux saisies diffèrent.</span>}
        </div>
        {error && <Notice kind="error">{error}</Notice>}
        <button type="submit" className="btn btn-primary" disabled={!valid || busy}>
          Changer le mot de passe
        </button>
      </form>
    </section>
  );
}

export default function Profile() {
  const { user, updateUser } = useSession();
  const [profile, setProfile] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    getProfile()
      .then(setProfile)
      .catch((e) => setError(e.message));
  }, []);

  const changed = (next) => {
    setProfile(next);
    updateUser(next);
  };

  return (
    <>
      <PageHeader title="Mon profil" subtitle="Votre photo, vos coordonnées et votre mot de passe." />
      {USE_MOCKS || error ? (
        <Notice kind="warning">{error || 'Le profil se modifie avec le serveur Saher.'}</Notice>
      ) : !profile ? (
        <Loading />
      ) : (
        <div className="profile-grid">
          <div className="profile-side">
            <PhotoCard user={{ ...profile, photo_version: user?.photo_version }} onChange={changed} />
            <section className="card small muted">
              <p>
                Identifiant : <strong>{profile.username}</strong>
              </p>
              <p>Rôle : {profile.role === 'admin' ? 'Administration' : 'Opérateur'}</p>
              <p>
                Dernière connexion :{' '}
                {profile.last_login_at ? formatDateTime(profile.last_login_at) : 'non enregistrée'}
              </p>
            </section>
          </div>
          <div className="profile-main">
            <InfoCard user={profile} onChange={changed} />
            <PasswordCard />
          </div>
        </div>
      )}
    </>
  );
}
