import { useState } from 'react';
import { DISMISS_REASONS, dismissalPayload } from '../constants/dismissReasons.js';
import { describeLocation, evidenceSrc } from '../utils/alertDisplay.js';

const EVIDENCE_BASE_URL = import.meta.env.VITE_EVIDENCE_BASE_URL ?? '';

function formatTime(iso) {
  return new Date(iso).toISOString().replace('T', ' ').slice(0, 19) + ' UTC';
}

function Evidence({ frames }) {
  if (!frames?.length) return <div className="muted">No evidence frames.</div>;
  return (
    <div className="evidence">
      <div className="muted">Evidence ({frames.length} frames, oldest first)</div>
      <ol className="evidence-strip">
        {frames.map((frame) => {
          const src = evidenceSrc(frame, EVIDENCE_BASE_URL);
          const name = frame.split('/').pop();
          return (
            <li key={frame} className="evidence-frame" title={frame}>
              {src ? (
                <a href={src} target="_blank" rel="noreferrer">
                  <img src={src} alt={`Evidence frame ${name}`} loading="lazy" />
                </a>
              ) : (
                <span className="evidence-name">{name}</span>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Location({ alert }) {
  const loc = describeLocation(alert.location);
  return (
    <div className={`location${loc.coarse ? ' location-coarse' : ''}`}>
      <div>
        Position: {loc.text}
        {loc.uncertainty && <strong> {loc.uncertainty}</strong>}
      </div>
      {loc.method && <div className="muted">{loc.method}</div>}
      {alert.bearing_deg != null && (
        <div className="muted">
          Bearing {alert.bearing_deg.toFixed(1)}&deg;
          {alert.elevation_deg != null && <> &middot; elevation {alert.elevation_deg.toFixed(1)}&deg;</>}
        </div>
      )}
      {loc.coarse && alert.location && (
        <div className="muted">Coarse position: check the bearing and the camera view.</div>
      )}
    </div>
  );
}

function DismissForm({ alertId, onSubmit, onCancel }) {
  const [code, setCode] = useState('');
  const [comment, setComment] = useState('');
  const selectId = `dismiss-reason-${alertId}`;

  const submit = (event) => {
    event.preventDefault();
    if (code) onSubmit(dismissalPayload(code, comment));
  };

  return (
    <form className="dismiss-form" onSubmit={submit}>
      <label htmlFor={selectId}>Reason for dismissal</label>
      <select id={selectId} value={code} onChange={(e) => setCode(e.target.value)} required>
        <option value="" disabled>
          Choose a reason…
        </option>
        {DISMISS_REASONS.map((r) => (
          <option key={r.code} value={r.code}>
            {r.label}
          </option>
        ))}
      </select>
      <textarea
        placeholder="Comment (optional)"
        value={comment}
        onChange={(e) => setComment(e.target.value)}
        rows={2}
      />
      <div className="alert-actions">
        <button type="submit" disabled={!code}>
          Dismiss alert
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export default function AlertPanel({ alerts, onDecision }) {
  const [dismissing, setDismissing] = useState(null);
  return (
    <div>
      <h2>Alerts ({alerts.length})</h2>
      {alerts.length === 0 && <p className="muted">No alerts.</p>}
      {alerts.map((a) => (
        <div key={a.alert_id} className={`alert-card ${a.status}`}>
          <div>
            <strong>{a.camera_id}</strong> &middot; {Math.round(a.confidence * 100)}%
          </div>
          <div className="muted">{formatTime(a.t_first_detection)}</div>
          <Location alert={a} />
          <Evidence frames={a.evidence_frames} />
          <div className="muted">
            {a.status} &middot; {Object.entries(a.models).map(([k, v]) => `${k}: ${v}`).join(', ')}
          </div>
          {a.status === 'PENDING_CONFIRMATION' && dismissing !== a.alert_id && (
            <div className="alert-actions">
              <button type="button" onClick={() => onDecision(a.alert_id, 'CONFIRM')}>
                Confirm
              </button>
              <button type="button" onClick={() => setDismissing(a.alert_id)}>
                Dismiss…
              </button>
            </div>
          )}
          {a.status === 'PENDING_CONFIRMATION' && dismissing === a.alert_id && (
            <DismissForm
              alertId={a.alert_id}
              onCancel={() => setDismissing(null)}
              onSubmit={(details) => {
                setDismissing(null);
                onDecision(a.alert_id, 'DISMISS', details);
              }}
            />
          )}
        </div>
      ))}
    </div>
  );
}
