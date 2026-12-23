import { useCallback, useEffect, useMemo, useState } from 'react';
import { Ban, Check, IdCard, RotateCcw, ShieldCheck, UserRound, UserX, Users as UsersIcon } from 'lucide-react';
import { getUsers, reviewUser } from '../api/client.js';
import { useToast } from '../components/Toasts.jsx';
import { EmptyState, Loading, Notice, PageHeader, StatCard } from '../components/ui.jsx';
import { useSession } from '../state/session.jsx';
import { ACCOUNT_STATUS, ROLE_LABELS } from '../utils/accounts.js';
import { formatDateTime } from '../utils/platform.js';
import Avatar from '../components/Avatar.jsx';
import UserCard from '../components/UserCard.jsx';

const RIGHTS = {
  operator: 'Tableau de bord, alertes, caméras, Tunisie ; confirme ou rejette les alertes.',
  admin: 'Tout ce que fait un opérateur, plus l’analyse, les caméras et les comptes.',
};

const FILTERS = [
  ['all', 'Tous'],
  ['pending', 'En attente'],
  ['active', 'Actifs'],
  ['rejected', 'Refusés'],
  ['disabled', 'Désactivés'],
];

const SUCCESS = {
  active: 'Compte validé',
  rejected: 'Demande refusée',
  disabled: 'Compte désactivé',
};

export default function UsersPage() {
  const { user } = useSession();
  const toast = useToast();
  const [users, setUsers] = useState(null);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState('all');
  const [busy, setBusy] = useState(null);
  const [opened, setOpened] = useState(null);

  const load = useCallback(() => {
    getUsers()
      .then(setUsers)
      .catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  const counts = useMemo(() => {
    const c = { all: users?.length ?? 0 };
    (users ?? []).forEach((u) => {
      c[u.status] = (c[u.status] ?? 0) + 1;
    });
    return c;
  }, [users]);

  // pending requests first, then the others by name
  const shown = useMemo(
    () =>
      (users ?? [])
        .filter((u) => filter === 'all' || u.status === filter)
        .sort((a, b) => (a.status === 'pending') === (b.status === 'pending') ? a.name.localeCompare(b.name) : a.status === 'pending' ? -1 : 1),
    [users, filter],
  );

  const act = async (account, change) => {
    setBusy(account.username);
    try {
      const updated = await reviewUser(account.username, change);
      setUsers((list) => list.map((u) => (u.username === updated.username ? updated : u)));
      toast({
        tone: 'success',
        title: change.status ? SUCCESS[change.status] : 'Rôle modifié',
        description: `${updated.name} : ${ROLE_LABELS[updated.role]}, ${ACCOUNT_STATUS[updated.status].label.toLowerCase()}.`,
      });
    } catch (e) {
      toast({ tone: 'error', title: 'Action impossible', description: e.message });
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader title="Utilisateurs" subtitle="Demandes de compte, rôles et accès à la plateforme." />
      {error && <Notice kind="error">{error}</Notice>}
      {!users && !error && <Loading variant="cards" rows={4} label="Chargement des comptes…" />}
      {users && (
        <>
          <div className="grid-stats">
            <StatCard icon={UsersIcon} label="Comptes" value={counts.all} />
            <StatCard icon={UserRound} label="En attente de validation" value={counts.pending ?? 0} tone={counts.pending ? 'red' : undefined} />
            <StatCard icon={Check} label="Actifs" value={counts.active ?? 0} />
            <StatCard icon={UserX} label="Refusés ou désactivés" value={(counts.rejected ?? 0) + (counts.disabled ?? 0)} />
          </div>
          <div className="segmented" role="tablist" aria-label="Filtrer les comptes">
            {FILTERS.map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={filter === key}
                className={filter === key ? 'active' : undefined}
                onClick={() => setFilter(key)}
              >
                {label}
                <span className="segmented-count">{counts[key] ?? 0}</span>
              </button>
            ))}
          </div>
          {shown.length === 0 ? (
            <div className="card">
              <EmptyState icon={UsersIcon} title="Aucun compte dans cette catégorie">
                Les demandes faites depuis « Créer un compte » apparaissent ici.
              </EmptyState>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="cards-on-mobile">
                <thead>
                  <tr>
                    <th>Personne</th>
                    <th>Statut</th>
                    <th>Rôle</th>
                    <th>Demande</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((u) => {
                    const self = u.username === user?.username;
                    const status = ACCOUNT_STATUS[u.status] ?? ACCOUNT_STATUS.active;
                    const working = busy === u.username;
                    return (
                      <tr key={u.username}>
                        <td data-label="Personne">
                          <div className="person">
                            <Avatar user={u} />
                            <div>
                              <strong>{u.name}</strong>
                              {self && <span className="muted small"> (vous)</span>}
                              <div className="muted small">{u.email ?? u.username}</div>
                            </div>
                          </div>
                        </td>
                        <td data-label="Statut">
                          <span className={`badge ${status.badge}`}>{status.label}</span>
                        </td>
                        <td data-label="Rôle">
                          <select
                            aria-label={`Rôle de ${u.name}`}
                            value={u.role}
                            disabled={self || working || u.status === 'rejected'}
                            onChange={(e) => act(u, { role: e.target.value })}
                            className="select-sm"
                            title={RIGHTS[u.role]}
                          >
                            <option value="operator">Opérateur</option>
                            <option value="admin">Admin</option>
                          </select>
                        </td>
                        <td className="small" data-label="Demande">
                          {u.requested_role && u.status === 'pending' ? (
                            <>
                              Rôle demandé : <strong>{ROLE_LABELS[u.requested_role]}</strong>
                            </>
                          ) : (
                            <span className="muted">{u.reviewed_by ? `Revu par ${u.reviewed_by}` : 'Compte de démonstration'}</span>
                          )}
                          {u.created_at && <div className="muted">{formatDateTime(u.created_at)}</div>}
                        </td>
                        <td data-label="Actions">
                          <div className="row-actions">
                            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpened(u)}>
                              <IdCard size={15} aria-hidden="true" /> Fiche
                            </button>
                            {u.status === 'pending' && (
                              <>
                                <button
                                  type="button"
                                  className="btn btn-success btn-sm"
                                  disabled={working}
                                  onClick={() => act(u, { status: 'active', role: u.requested_role ?? 'operator' })}
                                >
                                  <Check size={15} aria-hidden="true" /> Valider
                                </button>
                                <button type="button" className="btn btn-sm" disabled={working} onClick={() => act(u, { status: 'rejected' })}>
                                  <UserX size={15} aria-hidden="true" /> Refuser
                                </button>
                              </>
                            )}
                            {u.status === 'active' && !self && (
                              <button type="button" className="btn btn-sm" disabled={working} onClick={() => act(u, { status: 'disabled' })}>
                                <Ban size={15} aria-hidden="true" /> Désactiver
                              </button>
                            )}
                            {(u.status === 'disabled' || u.status === 'rejected') && (
                              <button type="button" className="btn btn-sm" disabled={working} onClick={() => act(u, { status: 'active' })}>
                                <RotateCcw size={15} aria-hidden="true" /> Réactiver
                              </button>
                            )}
                            {self && (
                              <span className="muted small">
                                <ShieldCheck size={14} aria-hidden="true" style={{ verticalAlign: '-2px' }} /> Vos droits
                                ne se modifient pas ici
                              </span>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {opened && <UserCard account={opened} onClose={() => setOpened(null)} />}
          <p className="muted small">
            Opérateur : {RIGHTS.operator} Admin : {RIGHTS.admin} Les mots de passe sont stockés hachés
            (bcrypt) ; un compte désactivé est déconnecté aussitôt.
          </p>
        </>
      )}
    </>
  );
}
