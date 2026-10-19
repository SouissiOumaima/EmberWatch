import Dashboard from './pages/Dashboard.jsx';

export default function App() {
  return (
    <div className="app">
      <header className="app-header">
        <h1>EmberWatch</h1>
        <span className="subtitle">Wildfire early warning</span>
      </header>
      <Dashboard />
    </div>
  );
}
