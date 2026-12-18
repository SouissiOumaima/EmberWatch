// Field missions of the control room, kept up to date by /ws/platform (status changes made on
// the field page appear here at once, with a toast).
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { USE_MOCKS, createMission as apiCreate, getMissions, subscribePlatform } from '../api/client.js';
import { useToast } from '../components/Toasts.jsx';
import { missionLabel } from '../utils/missions.js';

const MissionsContext = createContext({ missions: [], error: null, create: async () => null });

export function MissionsProvider({ children }) {
  const [missions, setMissions] = useState([]);
  const [error, setError] = useState(USE_MOCKS ? 'Les missions terrain demandent le serveur Saher.' : null);
  const toast = useToast();

  const upsert = useCallback((mission) => {
    setMissions((list) => [mission, ...list.filter((m) => m.id !== mission.id)]);
  }, []);

  useEffect(() => {
    if (USE_MOCKS) return undefined;
    getMissions()
      .then(setMissions)
      .catch((e) => setError(e.message));
    return subscribePlatform((event) => {
      if (event?.type !== 'mission') return;
      const m = event.mission;
      upsert(m);
      if (m.status !== 'created') {
        const last = m.history?.[m.history.length - 1];
        toast({
          tone: m.status === 'contained' ? 'success' : 'info',
          title: `Mission terrain : ${missionLabel(m.status).toLowerCase()}`,
          description: `Alerte ${m.alert_id.slice(0, 8)}${last?.by ? ` · ${last.by}` : ''}`,
        });
      }
    });
  }, [upsert, toast]);

  const create = useCallback(
    async (alertId) => {
      const created = await apiCreate(alertId);
      upsert(created.mission);
      return created;
    },
    [upsert],
  );

  const value = useMemo(() => ({ missions, error, create }), [missions, error, create]);
  return <MissionsContext.Provider value={value}>{children}</MissionsContext.Provider>;
}

export function useMissions() {
  return useContext(MissionsContext);
}
