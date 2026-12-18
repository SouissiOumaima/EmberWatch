// Small SVG line chart: one y axis, thin lines, dots on the evaluated points, a crosshair with a
// tooltip on hover, vertical markers (selected / retained threshold) and direct end labels.
import { useState } from 'react';
import { niceTicks, scale } from '../utils/lab.js';

const W = 560;
const H = 220;
const M = { top: 14, right: 84, bottom: 34, left: 46 };

export default function LineChart({
  series, // [{ key, label, color, points: [{ x, y }] }]
  xDomain,
  yMax,
  xLabel,
  yLabel,
  formatX = (v) => v,
  formatY = (v) => v,
  markers = [], // [{ x, label, tone: 'selected' | 'retained' }]
  title,
}) {
  const [hover, setHover] = useState(null);
  const ticks = niceTicks(yMax);
  const top = ticks[ticks.length - 1];
  const x = scale(xDomain, [M.left, W - M.right]);
  const y = scale([0, top], [H - M.bottom, M.top]);
  const xs = [...new Set(series.flatMap((s) => s.points.map((p) => p.x)))].sort((a, b) => a - b);
  const xTicks = niceTicks(xDomain[1]).filter((v) => v >= xDomain[0] && v <= xDomain[1]);

  const onMove = (e) => {
    const box = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * W;
    let best = null;
    xs.forEach((v) => {
      if (best == null || Math.abs(x(v) - px) < Math.abs(x(best) - px)) best = v;
    });
    setHover(best);
  };

  return (
    <figure className="viz-root line-chart">
      {title && <figcaption>{title}</figcaption>}
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`${title ?? yLabel} en fonction de ${xLabel}`}
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className="grid" />
            <text x={M.left - 8} y={y(t)} className="tick" textAnchor="end" dominantBaseline="middle">
              {formatY(t)}
            </text>
          </g>
        ))}
        {xTicks.map((t) => (
          <text key={t} x={x(t)} y={H - M.bottom + 16} className="tick" textAnchor="middle">
            {formatX(t)}
          </text>
        ))}
        <text x={(M.left + W - M.right) / 2} y={H - 4} className="axis-label" textAnchor="middle">
          {xLabel}
        </text>
        {markers.map((m) => (
          <g key={m.label} className={`marker marker-${m.tone}`}>
            <line x1={x(m.x)} x2={x(m.x)} y1={M.top} y2={H - M.bottom} />
            <text x={x(m.x) + 4} y={M.top + (m.tone === 'retained' ? 10 : 22)} className="marker-label">
              {m.label}
            </text>
          </g>
        ))}
        {series.map((s) => {
          const pts = s.points.filter((p) => p.y != null);
          const last = pts[pts.length - 1];
          return (
            <g key={s.key}>
              <polyline
                points={pts.map((p) => `${x(p.x)},${y(p.y)}`).join(' ')}
                fill="none"
                stroke={s.color}
                strokeWidth="2"
                strokeLinejoin="round"
              />
              {pts.map((p) => (
                <circle key={p.x} cx={x(p.x)} cy={y(p.y)} r="2.5" fill={s.color} />
              ))}
              {last && series.length > 1 && (
                <text x={x(last.x) + 6} y={y(last.y)} className="end-label" dominantBaseline="middle">
                  {s.label}
                </text>
              )}
            </g>
          );
        })}
        {hover != null && (
          <g className="crosshair">
            <line x1={x(hover)} x2={x(hover)} y1={M.top} y2={H - M.bottom} />
            {series.map((s) => {
              const p = s.points.find((q) => q.x === hover && q.y != null);
              return p ? <circle key={s.key} cx={x(p.x)} cy={y(p.y)} r="4.5" fill={s.color} className="ring" /> : null;
            })}
          </g>
        )}
        <rect x={M.left} y={M.top} width={W - M.left - M.right} height={H - M.top - M.bottom} fill="transparent" />
      </svg>
      {hover != null && (
        <div className="chart-tip" role="status">
          <strong>
            {xLabel} {formatX(hover)}
          </strong>
          {series.map((s) => {
            const p = s.points.find((q) => q.x === hover);
            return (
              <span key={s.key}>
                <span className="legend-swatch" style={{ background: s.color }} /> {s.label} :{' '}
                {p?.y != null ? formatY(p.y) : 'non évalué'}
              </span>
            );
          })}
        </div>
      )}
      {series.length > 1 && (
        <div className="chart-legend">
          {series.map((s) => (
            <span key={s.key}>
              <span className="legend-swatch" style={{ background: s.color }} /> {s.label}
            </span>
          ))}
        </div>
      )}
    </figure>
  );
}
