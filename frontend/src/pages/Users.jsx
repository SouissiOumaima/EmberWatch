import { useEffect, useState } from 'react';
import { ShieldCheck, UserRound } from 'lucide-react';
import { getUsers } from '../api/client.js';
import { Loading, Notice, PageHeader } from '../components/ui.jsx';
import { useSession } from '../state/session.jsx';

const ROLES = {
  operator: {
    label: 'Opérateur',
    badge: 'badge-ok',
    rights: 'Voit le tableau de bord, les alertes, les caméras et la Tunisie ; confirme ou rejette les alertes.',
  },
  admin: {
    label: 'Admin',
    badge: 'badge-info',
    rights: 'Tout ce que fait un opérateur, plus l’analyse, la gestion des caméras et cette page.',
  },
};

export default function UsersPage() {
  const { user } = useSession();
  const [users, setUsers] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    getUsers()
      .then(setUsers)
      .catch((e) => setError(e.message));
  }, []);

  return (
    <>
      <PageHeader title="Utilisateurs" subtitle="Comptes et rôles de la plateforme." />
      <Notice>
        Prototype : les deux comptes de démonstration sont définis dans le backend
        (backend/app/alerts/platform.py, documentés dans docs/demo.md). La création de comptes n'est pas
        encore prévue.
      </Notice>
      {error && <Notice kind="error">{error}</Notice>}
      {!users && !error && <Loading />}
      {users && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Nom</th>
                <th>Identifiant</th>
                <th>Rôle</th>
                <th>Droits</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.username}>
                  <td>
                    {u.role === 'admin' ? <ShieldCheck size={16} aria-hidden="true" /> : <UserRound size={16} aria-hidden="true" />}{' '}
                    <strong>{u.name}</strong>
                    {u.username === user?.username && <span className="muted small"> (vous)</span>}
                  </td>
                  <td>
                    <code>{u.username}</code>
                  </td>
                  <td>
                    <span className={`badge ${ROLES[u.role]?.badge ?? 'badge-info'}`}>{ROLES[u.role]?.label ?? u.role}</span>
                  </td>
                  <td className="small muted">{ROLES[u.role]?.rights}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
