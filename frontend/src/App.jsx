import { Navigate, Route, Routes } from 'react-router-dom';
import AppLayout from './components/AppLayout.jsx';
import AlertDetail from './pages/AlertDetail.jsx';
import AlertReport from './pages/AlertReport.jsx';
import Alerts from './pages/Alerts.jsx';
import Analysis from './pages/Analysis.jsx';
import Cameras from './pages/Cameras.jsx';
import Dashboard from './pages/Dashboard.jsx';
import ForgotPassword from './pages/ForgotPassword.jsx';
import Home from './pages/Home.jsx';
import Login from './pages/Login.jsx';
import Register from './pages/Register.jsx';
import Tunisia from './pages/Tunisia.jsx';
import UsersPage from './pages/Users.jsx';
import { LiveProvider } from './state/live.jsx';
import { RequireAuth } from './state/session.jsx';

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/connexion" element={<Login />} />
      <Route path="/inscription" element={<Register />} />
      <Route path="/mot-de-passe-oublie" element={<ForgotPassword />} />
      <Route
        path="/plateforme"
        element={
          <RequireAuth>
            <LiveProvider>
              <AppLayout />
            </LiveProvider>
          </RequireAuth>
        }
      >
        <Route index element={<Dashboard />} />
        <Route path="alertes" element={<Alerts />} />
        <Route path="alertes/:alertId" element={<AlertDetail />} />
        <Route path="cameras" element={<Cameras />} />
        <Route path="tunisie" element={<Tunisia />} />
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
