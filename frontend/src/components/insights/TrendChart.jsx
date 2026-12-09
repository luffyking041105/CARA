import { useId, useRef, useState } from 'react';

// One series over time on a fixed 0-100 scale (VHS or ERS), drawn from stored assessments only.
// Hover / focus shows the nearest assessment. An optional dashed reference line marks a rule threshold.
const W = 600;
const H = 180;
const PAD = { l: 34, r: 10, t: 10, b: 22 };

export default function TrendChart({ points, valueKey, color, label, threshold, thresholdLabel, format = (v) => v }) {
  const [hover, setHover] = useState(null);
  const svgRef = useRef(null);
  const gradId = useId().replace(/:/g, '');
  if (!points.length) return null;

  const t0 = new Date(points[0].created_at).getTime();
  const t1 = new Date(points[points.length - 1].created_at).getTime();
  const span = Math.max(1, t1 - t0);
  const x = (p, i) =>
    points.length === 1 ? (PAD.l + W - PAD.r) / 2 : t1 === t0
      ? PAD.l + (i / (points.length - 1)) * (W - PAD.l - PAD.r)
      : PAD.l + ((new Date(p.created_at).getTime() - t0) / span) * (W - PAD.l - PAD.r);
  const y = (v) => PAD.t + (1 - v / 100) * (H - PAD.t - PAD.b);
  const xy = points.map((p, i) => [x(p, i), y(p[valueKey])]);
  const line = xy.map(([a, b], i) => `${i ? 'L' : 'M'}${a.toFixed(1)} ${b.toFixed(1)}`).join(' ');
  const area = `${line} L${xy[xy.length - 1][0].toFixed(1)} ${y(0)} L${xy[0][0].toFixed(1)} ${y(0)} Z`;

  const onMove = (e) => {
    const r = svgRef.current.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    let best = 0;
    xy.forEach(([a], i) => {
      if (Math.abs(a - px) < Math.abs(xy[best][0] - px)) best = i;
    });
    setHover(best);
  };
  const hp = hover != null ? points[hover] : null;
  const fmtDate = (s) => new Date(s).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });

  return (
    <figure className="flex flex-col gap-2 m-0">
      <figcaption className="flex items-baseline justify-between gap-2">
        <span className="text-sm text-on-surface font-semibold">{label}</span>
        <span className="text-[11px] text-on-surface-variant">{points.length} assessment{points.length === 1 ? '' : 's'}</span>
      </figcaption>
      <div className="relative">
        <svg
          ref={svgRef}
          viewBox={`0 0 ${W} ${H}`}
          className="w-full h-48 overflow-visible touch-none"
          role="img"
          aria-label={`${label}: ${points.length} values from ${fmtDate(points[0].created_at)} to ${fmtDate(points[points.length - 1].created_at)}, latest ${format(points[points.length - 1][valueKey])}`}
          tabIndex={0}
          onPointerMove={onMove}
          onPointerLeave={() => setHover(null)}
          onFocus={() => setHover(points.length - 1)}
          onBlur={() => setHover(null)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowLeft') setHover((h) => Math.max(0, (h ?? points.length) - 1));
            if (e.key === 'ArrowRight') setHover((h) => Math.min(points.length - 1, (h ?? -1) + 1));
          }}
        >
          <defs>
            <linearGradient id={gradId} x1="0" x2="0" y1="0" y2="1">
              <stop stopColor={color} stopOpacity="0.18" />
              <stop offset="1" stopColor={color} stopOpacity="0" />
            </linearGradient>
          </defs>
          {[0, 50, 100].map((v) => (
            <g key={v}>
              <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} stroke="#31353d" strokeDasharray={v ? '3 3' : undefined} />
              <text x={PAD.l - 6} y={y(v) + 3} textAnchor="end" fontSize="10" fill="#8b919c">{v}</text>
            </g>
          ))}
          {threshold != null && (
            <g>
              <line x1={PAD.l} x2={W - PAD.r} y1={y(threshold)} y2={y(threshold)} stroke="#8b919c" strokeDasharray="6 4" strokeWidth="1" />
              <text x={PAD.l + 4} y={y(threshold) - 5} textAnchor="start" fontSize="10" fill="#c4c7d0" stroke="#191c23" strokeWidth="3" paintOrder="stroke">{thresholdLabel}</text>
            </g>
          )}
          {points.length > 1 && <path d={area} fill={`url(#${gradId})`} />}
          {points.length > 1 && <path d={line} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />}
          {xy.map(([a, b], i) => (
            <circle key={i} cx={a} cy={b} r={hover === i ? 5.5 : points.length > 40 ? 2 : 3.5} fill={color} stroke="#10131a" strokeWidth="2" />
          ))}
          {hp && <line x1={xy[hover][0]} x2={xy[hover][0]} y1={PAD.t} y2={y(0)} stroke="#8b919c" strokeWidth="1" />}
        </svg>
        {hp && (
          <div
            className="pointer-events-none absolute -top-2 z-10 -translate-x-1/2 -translate-y-full rounded-lg bg-surface-container-highest px-2.5 py-1.5 text-[11px] text-on-surface shadow-lg whitespace-nowrap"
            style={{ left: `${Math.min(88, Math.max(12, (xy[hover][0] / W) * 100))}%` }}
          >
            <div className="font-semibold">{format(hp[valueKey])}</div>
            <div className="text-on-surface-variant">{fmtDate(hp.created_at)} • P{hp.priority} {hp.recommendation}</div>
          </div>
        )}
      </div>
      <div className="flex justify-between text-[11px] text-on-surface-variant pl-8">
        <span>{fmtDate(points[0].created_at)}</span>
        {points.length > 1 && <span>{fmtDate(points[points.length - 1].created_at)}</span>}
      </div>
    </figure>
  );
}
