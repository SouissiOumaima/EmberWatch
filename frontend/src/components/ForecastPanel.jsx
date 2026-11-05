import { PROBABILITY_BINS } from '../utils/probability.js';

function ProbabilityLegend() {
  return (
    <div className="legend">
      <span className="muted">Next-day fire probability</span>
      <div className="legend-scale">
        {PROBABILITY_BINS.map((bin) => (
          <span key={bin.min} className="legend-item">
            <span className="legend-swatch" style={{ background: bin.color }} />
            &ge; {bin.min}
          </span>
        ))}
      </div>
    </div>
  );
}

export default function ForecastPanel({ forecasts, grids }) {
  return (
    <div>
      <h2>Spread forecasts ({forecasts.length})</h2>
      {forecasts.length === 0 && <p className="muted">No forecasts.</p>}
      {forecasts.map((f) => (
        <div key={f.forecast_id} className="forecast-card">
          <div>
            <strong>{f.fire_event_id}</strong> &middot; for {f.issued_for}
          </div>
          <div className="muted">
            {f.model} &middot; {f.calibrated ? 'calibrated' : 'not calibrated'} &middot;{' '}
            {f.input_days} input days &middot; {f.resolution_m} m
          </div>
          {f.top_drivers?.length > 0 && (
            <div className="muted">Main drivers: {f.top_drivers.join(', ')}</div>
          )}
          {!grids[f.forecast_id] && <div className="muted">Probability layer not available.</div>}
        </div>
      ))}
      <ProbabilityLegend />
    </div>
  );
}
