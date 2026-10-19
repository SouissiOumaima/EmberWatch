function formatTime(iso) {
  return new Date(iso).toISOString().replace('T', ' ').slice(0, 19) + ' UTC';
}

export default function AlertPanel({ alerts, onDecision }) {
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
          {a.bearing_deg != null && (
            <div className="muted">Bearing {a.bearing_deg.toFixed(1)}&deg;</div>
          )}
          <div className="muted">
            {a.status} &middot; {Object.entries(a.models).map(([k, v]) => `${k}: ${v}`).join(', ')}
          </div>
          {a.status === 'PENDING_CONFIRMATION' && (
            <div className="alert-actions">
              <button type="button" onClick={() => onDecision(a.alert_id, 'CONFIRM')}>
                Confirm
              </button>
              <button
                type="button"
                onClick={() => onDecision(a.alert_id, 'DISMISS', 'operator dismissed')}
              >
                Dismiss
              </button>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
