// Admin – threshold lab: the real FIgLib evaluations of the repository, threshold by threshold.
// The slider only stops on evaluated thresholds; nothing is interpolated.
import { useEffect, useMemo, useState } from 'react';
import { FlaskConical } from 'lucide-react';
import { getThresholdLab } from '../api/client.js';
import LineChart from '../components/LineChart.jsx';
import { EmptyState, Loading, Notice, PageHeader } from '../components/ui.jsx';
import { decimalFr, nearestIndex } from '../utils/lab.js';

const pct = (v) => (v == null ? '—' : `${decimalFr(v * 100, 1)} %`);

function Metrics({ title, m, note }) {
  return (
    <div className="card lab-metrics">
      <h3>{title}</h3>
      <dl className="kv">
        <dt>Fausses alarmes / caméra-jour</dt>
        <dd>{decimalFr(m.false_alarms_per_camera_day, 1)}</dd>
        <dt>Délai médian</dt>
        <dd>{m.median_delay_min == null ? '—' : `${decimalFr(m.median_delay_min, 1)} min`}</dd>
        <dt>Feux détectés</dt>
        <dd>{pct(m.detection_rate)}</dd>
        <dt>Précision (images)</dt>
        <dd>{m.precision == null ? <span className="muted">non évaluée à ce seuil</span> : decimalFr(m.precision, 3)}</dd>
        <dt>Rappel (images)</dt>
        <dd>{m.recall == null ? <span className="muted">non évalué à ce seuil</span> : decimalFr(m.recall, 3)}</dd>
      </dl>
      {note && <p className="muted small">{note}</p>}
    </div>
  );
}

export default function ThresholdLab() {
  const [lab, setLab] = useState(null);
  const [error, setError] = useState('');
  const [index, setIndex] = useState(0);

  useEffect(() => {
    getThresholdLab()
      .then((data) => {
        setLab(data);
        const retained = data.retained?.threshold ?? data.points[0]?.threshold;
        setIndex(nearestIndex(data.points, retained));
      })
      .catch((e) => setError(e.status === 404 ? `Évaluations absentes sur ce serveur (${e.message}).` : e.message));
  }, []);

  const points = lab?.points ?? [];
  const current = points[index];
  const retained = lab?.retained?.threshold;
  const baselineTest = lab?.evaluations?.baseline?.test;
  const domain = useMemo(
    () => (points.length ? [points[0].threshold, points[points.length - 1].threshold] : [0, 1]),
    [points],
  );

  const header = (
    <PageHeader
      title="Labo du seuil"
      subtitle="Ce que change le seuil de détection, d'après les vraies évaluations FIgLib du dépôt."
    />
  );
  if (error) {
    return (
      <>
        {header}
        <EmptyState icon={FlaskConical} title="Pas de courbe à afficher">
          {error} Les fichiers viennent de scripts/frame_detection/analysis_figlib.py.
        </EmptyState>
      </>
    );
  }
  if (!lab) return <Loading />;

  const markers = [
    { x: current.threshold, label: `choisi ${decimalFr(current.threshold, 4)}`, tone: 'selected' },
    ...(retained != null ? [{ x: retained, label: `retenu ${decimalFr(retained, 4)}`, tone: 'retained' }] : []),
  ];
  const xFmt = (v) => decimalFr(v, 2);

  return (
    <>
      {header}
      <Notice kind="info">
        Courbes de la règle {lab.rule} sur <strong>{lab.split}</strong>. Le curseur ne s'arrête que sur
        les {points.length} seuils évalués : aucune valeur n'est interpolée.
      </Notice>
      <div className="card lab-slider" data-tour="lab">
        <label htmlFor="lab-threshold">
          Seuil de détection : <strong>{decimalFr(current.threshold, 4)}</strong>
          {retained != null && Math.abs(current.threshold - retained) < 1e-9 && ' (retenu)'}
        </label>
        <input
          id="lab-threshold"
          type="range"
          min={0}
          max={points.length - 1}
          step={1}
          value={index}
          onChange={(e) => setIndex(Number(e.target.value))}
          aria-valuetext={`seuil ${decimalFr(current.threshold, 4)}`}
        />
        <div className="replay-times small muted">
          <span>{decimalFr(domain[0], 4)}</span>
          {retained != null && (
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setIndex(nearestIndex(points, retained))}>
              Aller au seuil évalué le plus proche du retenu
            </button>
          )}
          <span>{decimalFr(domain[1], 4)}</span>
        </div>
      </div>

      <div className="lab-grid">
        <Metrics title={`Au seuil ${decimalFr(current.threshold, 4)} (test)`} m={current} />
        {baselineTest && (
          <Metrics
            title={`Seuil retenu ${decimalFr(baselineTest.threshold, 4)} (test)`}
            m={baselineTest}
            note={`Choisi sur val (F1 = ${decimalFr(lab.retained?.val_f1, 3)}), puis mesuré une fois sur test : eval_hn.json.`}
          />
        )}
      </div>

      <div className="lab-charts">
        <div className="card">
          <LineChart
            title="Fausses alarmes par caméra et par jour"
            series={[
              {
                key: 'fa',
                label: 'Fausses alarmes',
                color: 'var(--series-1)',
                points: points.map((p) => ({ x: p.threshold, y: p.false_alarms_per_camera_day })),
              },
            ]}
            xDomain={domain}
            yMax={Math.max(...points.map((p) => p.false_alarms_per_camera_day))}
            xLabel="seuil"
            yLabel="fausses alarmes / caméra-jour"
            formatX={xFmt}
            formatY={(v) => decimalFr(v, v < 10 && v % 1 ? 1 : 0)}
            markers={markers}
          />
        </div>
        <div className="card">
          <LineChart
            title="Précision et rappel (images)"
            series={[
              {
                key: 'precision',
                label: 'Précision',
                color: 'var(--series-1)',
                points: points.filter((p) => p.precision != null).map((p) => ({ x: p.threshold, y: p.precision })),
              },
              {
                key: 'recall',
                label: 'Rappel',
                color: 'var(--series-2)',
                points: points.filter((p) => p.recall != null).map((p) => ({ x: p.threshold, y: p.recall })),
              },
            ]}
            xDomain={domain}
            yMax={1}
            xLabel="seuil"
            yLabel="valeur"
            formatX={xFmt}
            formatY={(v) => decimalFr(v, 2)}
            markers={markers}
          />
          <p className="muted small">
            Points seulement là où la courbe précision-rappel a exactement le même seuil (
            {points.filter((p) => p.precision != null).length} sur {points.length}).
          </p>
        </div>
      </div>

      <details className="card lab-table">
        <summary>Voir les données ({points.length} seuils)</summary>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Seuil</th>
                <th>FA / caméra-jour</th>
                <th>Délai médian (min)</th>
                <th>Feux détectés</th>
                <th>Précision</th>
                <th>Rappel</th>
              </tr>
            </thead>
            <tbody>
              {points.map((p, i) => (
                <tr key={p.threshold} className={i === index ? 'selected' : undefined}>
                  <td>{decimalFr(p.threshold, 4)}</td>
                  <td>{decimalFr(p.false_alarms_per_camera_day, 1)}</td>
                  <td>{p.median_delay_min == null ? '—' : decimalFr(p.median_delay_min, 1)}</td>
                  <td>{pct(p.detection_rate)}</td>
                  <td>{p.precision == null ? '—' : decimalFr(p.precision, 3)}</td>
                  <td>{p.recall == null ? '—' : decimalFr(p.recall, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <p className="muted small">
        Sources : {Object.values(lab.sources).join(' · ')}. Précision et rappel sont comptés image par
        image ; « feux détectés » compte les séquences.
      </p>
    </>
  );
}
