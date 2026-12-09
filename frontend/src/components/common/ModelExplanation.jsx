import StatusTag from './StatusTag';

// "Why the model predicted this": the backend's per-feature attribution for ONE prediction
// (TreeSHAP for XGBoost models, decision-path attribution for random forests; see backend/cara_core/attribution.py).
// The parts add up exactly: average prediction + every feature's push = this prediction.
// Diverging bars around a zero line; the sign is also written (+/−), so meaning never depends on colour alone.

const isProb = (a) => a.unit === 'probability';

function fmtValue(a, x) {
  if (isProb(a)) return `${(x * 100).toFixed(1)}%`;
  return `${x.toFixed(Math.abs(x) >= 100 ? 0 : 1)} ${a.unit}`;
}

function fmtPush(a, x) {
  const sign = x > 0 ? '+' : x < 0 ? '−' : '±';
  const m = Math.abs(x);
  if (isProb(a)) return `${sign}${(m * 100).toFixed(1)} pts`;
  return `${sign}${m.toFixed(m >= 10 ? 1 : 2)}`;
}

function fmtInput(v) {
  if (v == null) return 'not given';
  if (Number.isInteger(v)) return String(v);
  const m = Math.abs(v);
  if (m === 0) return '0';
  return m >= 100 ? v.toFixed(0) : m >= 1 ? v.toFixed(2) : m >= 0.01 ? v.toFixed(3) : v.toExponential(1); // e.g. −4.2e-4
}

function PushRow({ a, label, input, push, scale }) {
  const width = scale > 0 ? Math.max(1.5, (Math.abs(push) / scale) * 50) : 0;
  const up = push >= 0;
  const tip = `${label}${input !== undefined ? ` = ${fmtInput(input)}` : ''}: ${up ? 'raised' : 'lowered'} the ${a.target} by ${fmtPush(a, push).slice(1)}`;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)_4.5rem] items-center gap-3 py-1 group" title={tip}>
      <div className="min-w-0">
        <div className="text-xs text-on-surface font-medium truncate">{label}</div>
        {input !== undefined && <div className="text-[11px] text-on-surface-variant font-mono truncate">value {fmtInput(input)}</div>}
      </div>
      <div className="relative h-3" aria-hidden="true">
        <div className="absolute inset-y-[-4px] left-1/2 w-px bg-outline-variant" />
        <div
          className={`absolute top-0 h-3 group-hover:brightness-125 ${up ? 'bg-primary rounded-r-[4px]' : 'bg-secondary rounded-l-[4px]'}`}
          style={up ? { left: '50%', width: `${width}%` } : { right: '50%', width: `${width}%` }}
        />
      </div>
      <div className="text-xs font-mono font-semibold text-on-surface text-right whitespace-nowrap">{fmtPush(a, push)}</div>
    </div>
  );
}

export default function ModelExplanation({ attribution: a, title = 'Why the model predicted this', subject, className = '' }) {
  if (!a) return null;
  if (a.method === 'unavailable') {
    return (
      <p className={`text-xs text-on-surface-variant ${className}`}>
        No explanation for this prediction (the explainer failed: {a.error}). The prediction itself is unaffected.
      </p>
    );
  }
  const rest = a.other_features ?? { count: 0, contribution: 0 };
  const scale = Math.max(...a.top.map((t) => Math.abs(t.contribution)), Math.abs(rest.contribution), 1e-9);

  return (
    <div className={`flex flex-col gap-3 ${className}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="material-symbols-outlined text-primary text-[20px]" aria-hidden="true">insights</span>
        <h3 className="text-sm text-on-surface font-semibold">{title}{subject ? `: ${subject}` : ''}</h3>
        <StatusTag kind="backend">model explanation</StatusTag>
      </div>

      <p className="text-xs text-on-surface-variant leading-snug">
        Starting from the model's average ({fmtValue(a, a.base_value)}), each input below pushed the {a.target} up or down,
        ending at <span className="text-on-surface font-semibold">{fmtValue(a, a.prediction)}</span>.
      </p>

      <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-on-surface-variant">
        <span className="flex items-center gap-1.5"><span className="inline-block w-2.5 h-2.5 rounded-sm bg-secondary" />− lowers it</span>
        <span className="flex items-center gap-1.5">raises it + <span className="inline-block w-2.5 h-2.5 rounded-sm bg-primary" /></span>
      </div>

      <div className="flex flex-col divide-y divide-surface-container-high/40">
        {a.top.map((t) => (
          <PushRow key={t.feature} a={a} label={t.label} input={t.value} push={t.contribution} scale={scale} />
        ))}
        {rest.count > 0 && (
          <PushRow a={a} label={`${rest.count} other inputs together`} push={rest.contribution} scale={scale} />
        )}
      </div>

      <p className="text-[11px] text-on-surface-variant leading-snug">
        Method: {a.method}. {a.note}
      </p>
    </div>
  );
}
