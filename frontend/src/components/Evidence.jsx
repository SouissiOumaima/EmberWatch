import { useEffect, useState } from 'react';
import { ImageOff, Pause, Play } from 'lucide-react';
import { evidenceSrc } from '../utils/alertDisplay.js';
import { HPWREN_CREDIT_TEXT, HPWREN_URL, isFigLibFrame } from '../utils/credits.js';

export const EVIDENCE_BASE_URL = import.meta.env.VITE_EVIDENCE_BASE_URL ?? '';

function frameName(frame) {
  return frame.split('/').pop();
}

// One evidence frame with the alert box drawn on it (box in preprocessed-frame pixels).
export function EvidenceFrame({ frame, box, dashed = false, label }) {
  const src = evidenceSrc(frame, EVIDENCE_BASE_URL);
  const [failed, setFailed] = useState(false);
  if (!src || failed) {
    return (
      <div className="timelapse-missing">
        <div>
          <ImageOff size={28} aria-hidden="true" />
          <p className="small">Image non disponible : {frameName(frame)}</p>
        </div>
      </div>
    );
  }
  return (
    <>
      <img src={src} alt={label ?? `Image de preuve ${frameName(frame)}`} onError={() => setFailed(true)} />
      {box && (
        <svg viewBox={`0 0 ${box.frame_width} ${box.frame_height}`} preserveAspectRatio="none" aria-hidden="true">
          <rect
            x={box.box[0]}
            y={box.box[1]}
            width={Math.max(box.box[2] - box.box[0], 4)}
            height={Math.max(box.box[3] - box.box[1], 4)}
            fill="none"
            stroke="#ff2d3a"
            strokeWidth="5"
            strokeDasharray={dashed ? '14 10' : undefined}
          />
        </svg>
      )}
    </>
  );
}

// Credit line HPWREN requires under every FIgLib image (CC BY-NC 4.0); nothing for other images.
export function HpwrenCredit({ frame }) {
  if (!isFigLibFrame(frame)) return null;
  return (
    <p className="hpwren-credit">
      {HPWREN_CREDIT_TEXT} (
      <a href={HPWREN_URL} target="_blank" rel="noreferrer">
        {HPWREN_URL}
      </a>
      )
    </p>
  );
}

// Time-lapse of the evidence frames (oldest first); the box is the one of the last frame, the
// frame that raised the alert, and is drawn dashed on the earlier frames as a guide.
export default function EvidenceViewer({ frames, box, index, onIndex }) {
  const [playing, setPlaying] = useState(true);
  useEffect(() => {
    if (!playing || frames.length < 2) return undefined;
    const timer = setInterval(() => onIndex((i) => (i + 1) % frames.length), 1200);
    return () => clearInterval(timer);
  }, [playing, frames.length, onIndex]);

  if (!frames.length) {
    return <p className="muted">Aucune image de preuve jointe à cette alerte.</p>;
  }
  const last = frames.length - 1;
  return (
    <div className="evidence">
      <div className="timelapse">
        <EvidenceFrame
          frame={frames[index]}
          box={box}
          dashed={index !== last}
          label={`Image ${index + 1} sur ${frames.length}${index === last ? ", celle qui déclenche l'alerte" : ''}`}
        />
      </div>
      <HpwrenCredit frame={frames[index]} />
      <div className="actions" style={{ marginTop: '0.5rem', alignItems: 'center' }}>
        <button type="button" className="btn btn-sm" onClick={() => setPlaying((p) => !p)}>
          {playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
          {playing ? 'Pause' : 'Lecture'}
        </button>
        <span className="muted small">
          Image {index + 1} / {frames.length} · {frameName(frames[index])}
          {index === last ? ' · image qui déclenche l’alerte' : ''}
        </span>
      </div>
      <div className="thumbs">
        {frames.map((f, i) => (
          <button
            key={f}
            type="button"
            className={`thumb evidence-frame${i === index ? ' active' : ''}`}
            onClick={() => {
              setPlaying(false);
              onIndex(() => i);
            }}
            aria-label={`Afficher l'image ${i + 1}`}
          >
            {evidenceSrc(f, EVIDENCE_BASE_URL) ? (
              <img src={evidenceSrc(f, EVIDENCE_BASE_URL)} alt="" />
            ) : (
              frameName(f)
            )}
          </button>
        ))}
      </div>
      <p className="muted small" style={{ marginTop: '0.4rem' }}>
        {box
          ? `Cadre rouge : boîte de détection de l'image qui déclenche l'alerte${
              box.original_size_known ? '' : ' (taille d’origine de la séquence inconnue : position approchée)'
            }.`
          : 'Boîte de détection non disponible pour cette caméra.'}
      </p>
    </div>
  );
}
