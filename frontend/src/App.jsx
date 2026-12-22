import { useEffect } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import AppLayout from './components/AppLayout.jsx';
import AlertDetail from './pages/AlertDetail.jsx';
import AlertReport from './pages/AlertReport.jsx';
import Alerts from './pages/Alerts.jsx';
import Analysis from './pages/Analysis.jsx';
import Audit from './pages/Audit.jsx';
import Coverage from './pages/Coverage.jsx';
import Field from './pages/Field.jsx';
import Health from './pages/Health.jsx';
import Missions from './pages/Missions.jsx';
import Profile from './pages/Profile.jsx';
import Replay from './pages/Replay.jsx';
import ResetPassword from './pages/ResetPassword.jsx';
import ShiftReport from './pages/ShiftReport.jsx';
import ThresholdLab from './pages/ThresholdLab.jsx';
import Cameras from './pages/Cameras.jsx';
import Dashboard from './pages/Dashboard.jsx';
import ForgotPassword from './pages/ForgotPassword.jsx';
import Home from './pages/Home.jsx';
import Login from './pages/Login.jsx';
import Register from './pages/Register.jsx';
import Tunisia from './pages/Tunisia.jsx';
import UsersPage from './pages/Users.jsx';
import { LiveProvider } from './state/live.jsx';
import { MissionsProvider } from './state/missions.jsx';
import { RequireAuth } from './state/session.jsx';
import { pageTitle } from './utils/pageTitle.js';

export default function App() {
  const { pathname } = useLocation();
  useEffect(() => {
    document.title = pageTitle(pathname);
  }, [pathname]);
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/connexion" element={<Login />} />
      <Route path="/inscription" element={<Register />} />
      <Route path="/mot-de-passe-oublie" element={<ForgotPassword />} />
      <Route path="/reinitialiser" element={<ResetPassword />} />
      <Route path="/terrain/:token" element={<Field />} />
      <Route
        path="/plateforme"
        element={
          <RequireAuth>
            <LiveProvider>
              <MissionsProvider>
                <AppLayout />
              </MissionsProvider>
            </LiveProvider>
          </RequireAuth>
        }
      >
        <Route index element={<Dashboard />} />
        <Route path="alertes" element={<Alerts />} />
        <Route path="alertes/:alertId" element={<AlertDetail />} />
        <Route path="cameras" element={<Cameras />} />
        <Route path="tunisie" element={<Tunisia />} />
        <Route path="missions" element={<Missions />} />
        <Route path="rejeu" element={<Replay />} />
        <Route path="rapport-de-garde" element={<ShiftReport />} />
        <Route path="profil" element={<Profile />} />
        {[
          ['labo-seuil', <ThresholdLab key="lab" />],
          ['couverture', <Coverage key="cov" />],
          ['sante', <Health key="health" />],
          ['journal', <Audit key="audit" />],
        ].map(([path, page]) => (
          <Route key={path} path={path} element={<RequireAuth admin>{page}</RequireAuth>} />
        ))}
        <Route
          path="analyse"
          element={
            <RequireAuth admin>
              <Analysis />
            </RequireAuth>
          }
        />
        <Route
          path="utilisateurs"
          element={
            <RequireAuth admin>
              <UsersPage />
            </RequireAuth>
          }
        />
      </Route>
      <Route
        path="/plateforme/alertes/:alertId/rapport"
        element={
          <RequireAuth>
            <LiveProvider>
              <AlertReport />
            </LiveProvider>
          </RequireAuth>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
