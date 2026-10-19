import { useEffect, useState } from 'react';
import { decideAlert, getAlerts, getForecasts, subscribeAlerts } from '../api/client.js';
import AlertPanel from '../components/AlertPanel.jsx';
import CameraWall from '../components/CameraWall.jsx';
import MapView from '../components/MapView.jsx';

function upsert(list, alert) {
  const others = list.filter((a) => a.alert_id !== alert.alert_id);
  return [alert, ...others];
}

export default function Dashboard() {
  const [alerts, setAlerts] = useState([]);
  const [forecasts, setForecasts] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    getAlerts().then(setAlerts).catch((e) => setError(e.message));
    getForecasts().then(setForecasts).catch((e) => setError(e.message));
    return subscribeAlerts((alert) => setAlerts((list) => upsert(list, alert)));
  }, []);

  const onDecision = async (alertId, decision, reason) => {
    try {
      const updated = await decideAlert(alertId, decision, reason);
      setAlerts((list) => upsert(list, updated));
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <main className="dashboard">
      <section className="panel map-panel">
        <MapView alerts={alerts} forecasts={forecasts} />
      </section>
      <section className="panel">
        {error && <p className="muted">Error: {error}</p>}
        <AlertPanel alerts={alerts} onDecision={onDecision} />
      </section>
      <section className="panel camera-wall">
        <CameraWall alerts={alerts} />
      </section>
    </main>
  );
}
