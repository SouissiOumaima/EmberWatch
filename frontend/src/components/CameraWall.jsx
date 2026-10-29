// Placeholder: replayed camera streams will be shown here.
export default function CameraWall({ cameras, alerts }) {
  const pending = new Set(
    alerts.filter((a) => a.status === 'PENDING_CONFIRMATION').map((a) => a.camera_id),
  );

  return (
    <div>
      <h2>Cameras ({cameras.length})</h2>
      {cameras.length === 0 && <p className="muted">No camera streams yet.</p>}
      <div className="camera-tiles">
        {cameras.map((camera) => (
          <div
            key={camera.camera_id}
            className={`camera-tile${pending.has(camera.camera_id) ? ' alerting' : ''}`}
          >
            <span>{camera.camera_id}</span>
            <span className="camera-meta">
              {camera.heading_deg}&deg; &middot; {camera.height_m} m
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
