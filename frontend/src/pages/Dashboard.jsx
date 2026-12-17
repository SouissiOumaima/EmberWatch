import { useEffect, useState } from 'react';
import {
  decideAlert,
  getAlerts,
  getCameras,
  getForecastGrids,
  getForecasts,
  subscribeAlerts,
} from '../api/client.js';
import AlertPanel from '../components/AlertPanel.jsx';
import CameraWall from '../components/CameraWall.jsx';
import ConnectionStatus from '../components/ConnectionStatus.jsx';
import ForecastPanel from '../components/ForecastPanel.jsx';
import MapView from '../components/MapView.jsx';

function upsert(list, alert) {
  const others = list.filter((a) => a.alert_id !== alert.alert_id);
  return [alert, ...others];
}

export default function Dashboard() {
  const [alerts, setAlerts] = useState([]);
  const [cameras, setCameras] = useState([]);
  const [forecasts, setForecasts] = useState([]);
  const [grids, setGrids] = useState({});
  const [error, setError] = useState(null);
  const [connection, setConnection] = useState({ status: 'connecting', attempt: 0 });

  useEffect(() => {
    getAlerts().then(setAlerts).catch((e) => setError(e.message));
    getCameras().then(setCameras).catch((e) => setError(e.message));
    getForecasts()
      .then((list) => {
        setForecasts(list);
        return getForecastGrids(list);
      })
      .then(setGrids)
      .catch((e) => setError(e.message));
    return subscribeAlerts(
      (alert) => setAlerts((list) => upsert(list, alert)),
      (state) => {
        setConnection({ ...state, since: Date.now() });
        // Back online (first connection or after a drop): the error of the outage is stale, and
        // alerts decided or created meanwhile are only in the backend, so reload the list.
        if (state.status === 'open') {
          setError(null);
          getAlerts().then(setAlerts).catch((e) => setError(e.message));
        }
      },
    );
  }, []);

  const onDecision = async (alertId, decision, details) => {
    try {
      const updated = await decideAlert(alertId, decision, details);
      setAlerts((list) => upsert(list, updated));
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <main className="dashboard">
      <section className="panel map-panel">
        <MapView alerts={alerts} cameras={cameras} forecasts={forecasts} grids={grids} />
      </section>
      <section className="panel alerts-panel">
        <ConnectionStatus state={connection} />
        {error && <p className="muted">Error: {error}</p>}
        <AlertPanel alerts={alerts} onDecision={onDecision} />
      </section>
      <section className="panel forecast-panel">
        <ForecastPanel forecasts={forecasts} grids={grids} />
      </section>
      <section className="panel camera-wall">
        <CameraWall cameras={cameras} alerts={alerts} />
      </section>
    </main>
  );
}
