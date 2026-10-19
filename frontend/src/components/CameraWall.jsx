// Placeholder: replayed camera streams will be shown here.
export default function CameraWall({ alerts }) {
  const cameras = [...new Set(alerts.map((a) => a.camera_id))];

  return (
    <div>
      <h2>Cameras</h2>
      {cameras.length === 0 && <p className="muted">No camera streams yet.</p>}
      <div className="camera-tiles">
        {cameras.map((id) => (
          <div key={id} className="camera-tile">
            {id}
          </div>
        ))}
      </div>
    </div>
  );
}
