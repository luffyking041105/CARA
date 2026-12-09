import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getInsights } from '../api/caraApi';
import { useApiStatus } from '../context/ApiStatusContext';
import { useAuth } from '../context/AuthContext';
import StatusTag from '../components/common/StatusTag';
import TrendChart from '../components/insights/TrendChart';
import { BADGE_CLASS } from '../utils/decisionRules';

// Journey Insights: a summary of the signed-in driver's OWN stored assessments (GET /insights). Nothing is
// simulated here: with no stored history the screen says so and shows how to build one.
const RANGES = [
  { days: 1, label: '24 h' },
  { days: 7, label: '7 days' },
  { days: 30, label: '30 days' },
  { days: 365, label: '1 year' },
];
const PRIORITY = { 'Emergency Alert': 1, 'Take Rest': 2, 'Slow Down': 3, 'Vehicle Service': 4, 'Safe Driving': 5 };
const COMPONENT_LABEL = { battery: 'Battery', engine: 'Engine', brakes: 'Brakes', tires: 'Tyres' };
const card = 'rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-lg flex flex-col gap-space-md';

function Stat({ label, value, sub }) {
  return (
    <div className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-md flex flex-col gap-1">
      <span className="text-[11px] uppercase tracking-wider text-on-surface-variant">{label}</span>
      <span className="text-3xl text-on-surface font-semibold font-mono">{value}</span>
      {sub && <span className="text-[11px] text-on-surface-variant">{sub}</span>}
    </div>
  );
}

// Horizontal bars with the value written next to each bar (labels in text colour, never only colour).
function Bars({ rows, max, barClass = () => 'bg-primary', format = (v) => v }) {
  return (
    <ul className="flex flex-col gap-2">
      {rows.map((r) => (
        <li key={r.key} className="grid grid-cols-[8.5rem_1fr_3.5rem] items-center gap-2 text-xs">
          <span className="text-on-surface truncate">{r.label}</span>
          <span className="h-3 rounded-full bg-surface-container-high overflow-hidden" title={`${r.label}: ${format(r.value)}`}>
            <span className={`block h-full rounded-full ${barClass(r)}`} style={{ width: `${max ? Math.max(r.value ? 2 : 0, (r.value / max) * 100) : 0}%` }} />
          </span>
          <span className="text-on-surface font-mono text-right">{format(r.value)}</span>
        </li>
      ))}
    </ul>
  );
}

export default function InsightsPage() {
  const api = useApiStatus();
  const { displayName } = useAuth();
  const [days, setDays] = useState(30);
  const [state, setState] = useState({ status: 'loading' });
  const online = api.status === 'online';

  const load = useCallback(async () => {
    setState((s) => ({ ...s, status: 'loading' }));
    try {
      setState({ status: 'done', data: await getInsights(days) });
    } catch (e) {
      setState({ status: 'error', error: e.message });
    }
  }, [days]);

  useEffect(() => {
    if (online) load();
  }, [online, load]);

  const d = state.data;
  const recRows = d ? Object.entries(d.recommendations).map(([k, v]) => ({ key: k, label: k, value: v, priority: PRIORITY[k] })) : [];
  const recMax = Math.max(0, ...recRows.map((r) => r.value));
  const moodRows = d ? Object.entries(d.moods).map(([k, v]) => ({ key: k, label: k, value: v })) : [];
  const compRows = d ? Object.entries(d.components).map(([k, v]) => ({ key: k, label: COMPONENT_LABEL[k] ?? k, value: v.mean, min: v.min })) : [];
  const weatherRows = d ? Object.entries(d.weather).map(([k, v]) => ({ key: k, label: k, value: v })) : [];

  return (
    <div className="flex flex-col w-full gap-space-xl max-w-7xl mx-auto pb-12">
      <section className="flex flex-col gap-2 pb-2 border-b border-surface-container-high/60">
        <div className="flex flex-wrap items-center gap-2 text-primary text-xs uppercase tracking-widest font-semibold">
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">insights</span>
          <span>From your stored assessments</span>
          <StatusTag kind={online ? 'backend' : 'not-implemented'}>{online ? null : 'API offline'}</StatusTag>
        </div>
        <h1 className="text-3xl lg:text-4xl text-on-surface font-semibold tracking-tight">Journey Insights</h1>
        <p className="text-on-surface-variant text-sm max-w-3xl">
          A summary of every assessment saved to {displayName}'s history: which recommendations CARA gave, how vehicle health
          (VHS) and road risk (ERS) changed, and how you reported feeling. Random test scenarios are counted and flagged as demo.
        </p>
      </section>

      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Time range">
        {RANGES.map((r) => (
          <button
            key={r.days}
            type="button"
            onClick={() => setDays(r.days)}
            aria-pressed={days === r.days}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold ${days === r.days ? 'bg-primary-container text-on-primary-container' : 'bg-surface-container-high text-on-surface hover:bg-surface-bright'}`}
          >
            {r.label}
          </button>
        ))}
        <button type="button" onClick={load} disabled={!online} className="ml-auto px-3 py-1.5 rounded-lg bg-surface-container-high text-on-surface text-xs font-semibold flex items-center gap-1 hover:bg-surface-bright disabled:opacity-50">
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">refresh</span>Refresh
        </button>
      </div>

      {!online && <p role="status" className="text-sm text-on-surface-variant">The CARA API is offline, so your history cannot be read.</p>}
      {online && state.status === 'loading' && !d && <p role="status" className="text-sm text-on-surface-variant">Loading your history…</p>}
      {state.status === 'error' && <p role="alert" className="rounded-2xl bg-error-container/30 border border-error/40 p-space-md text-sm text-on-surface">{state.error}</p>}

      {d && d.count === 0 && (
        <div className={`${card} items-start`}>
          <h2 className="text-base text-on-surface font-semibold">No stored assessments in this period</h2>
          <p className="text-sm text-on-surface-variant">
            Insights appear once assessments are saved to your history. Press <strong>Start CARA</strong> or <strong>New scenario</strong> (with
            “Save CARA's assessments” on in Settings), or run one on the Recommendations screen with “Save” ticked.
          </p>
          <div className="flex gap-2">
            <Link to="/recommendations" className="px-4 py-2 rounded-xl bg-primary-container text-on-primary-container text-xs font-semibold">Run an assessment</Link>
            <Link to="/settings" className="px-4 py-2 rounded-xl bg-surface-container-high text-on-surface text-xs font-semibold">Settings</Link>
          </div>
        </div>
      )}

      {d && d.count > 0 && (
        <>
          <section className="grid grid-cols-2 lg:grid-cols-4 gap-space-md" aria-label="Summary">
            <Stat label="Assessments" value={d.count} sub={d.demo_count ? `${d.demo_count} random test scenario${d.demo_count === 1 ? '' : 's'} (demo)` : 'all from your inputs'} />
            <Stat label="Average VHS" value={d.vhs.mean} sub={`range ${d.vhs.min}–${d.vhs.max}${d.vhs.change_halves != null ? ` • ${d.vhs.change_halves >= 0 ? '+' : ''}${d.vhs.change_halves} later vs earlier` : ''}`} />
            <Stat label="Average ERS" value={d.ers.mean} sub={`range ${d.ers.min}–${d.ers.max}`} />
            <Stat label="High road risk" value={`${Math.round(d.ers.high_risk_share * 100)}%`} sub="of assessments with ERS ≥ 60" />
          </section>

          <section className="grid grid-cols-1 xl:grid-cols-2 gap-space-lg">
            <div className={card}>
              <TrendChart points={d.points ?? []} valueKey="vhs" color="#00d4ff" label="Vehicle Health Score (VHS)" threshold={60} thresholdLabel="VHS < 60: Vehicle Service" />
            </div>
            <div className={card}>
              <TrendChart points={d.points ?? []} valueKey="ers" color="#b6c4ff" label="Environmental Risk Score (ERS)" threshold={60} thresholdLabel="ERS ≥ 60: Slow Down" />
            </div>
          </section>

          <section className="grid grid-cols-1 lg:grid-cols-2 gap-space-lg">
            <div className={card}>
              <h2 className="text-base text-on-surface font-semibold">Recommendations given</h2>
              <Bars rows={recRows} max={recMax} barClass={(r) => BADGE_CLASS[r.priority].split(' ')[0]} />
              <p className="text-[11px] text-on-surface-variant">Bar colours follow the priority badges used on every screen; the label and number say the same.</p>
            </div>
            <div className={card}>
              <h2 className="text-base text-on-surface font-semibold">Average component health</h2>
              {compRows.length ? (
                <Bars rows={compRows} max={100} format={(v) => `${v}%`} />
              ) : (
                <p className="text-xs text-on-surface-variant">No component values stored.</p>
              )}
              {compRows.length > 0 && (
                <p className="text-[11px] text-on-surface-variant">
                  Lowest seen: {compRows.map((r) => `${r.label} ${r.min}%`).join(' • ')}. Model predictions on demo records, not measurements of your car.
                </p>
              )}
            </div>
            <div className={card}>
              <h2 className="text-base text-on-surface font-semibold">How you reported feeling</h2>
              <Bars rows={moodRows} max={Math.max(...moodRows.map((r) => r.value))} />
              <p className="text-[11px] text-on-surface-variant">Self-reported mood at each assessment. Not a diagnosis.</p>
            </div>
            <div className={card}>
              <h2 className="text-base text-on-surface font-semibold">Weather on your assessments</h2>
              {weatherRows.length ? <Bars rows={weatherRows} max={Math.max(...weatherRows.map((r) => r.value))} /> : <p className="text-xs text-on-surface-variant">No weather stored.</p>}
            </div>
          </section>

          <section className={card}>
            <h2 className="text-base text-on-surface font-semibold">Highlights</h2>
            <ul className="flex flex-col gap-2 text-sm">
              <li className="flex flex-wrap items-center gap-2">
                <span className="text-on-surface-variant w-28">Latest</span>
                <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${BADGE_CLASS[d.latest.priority]}`}>P{d.latest.priority} {d.latest.recommendation}</span>
                <span className="text-on-surface-variant text-xs">{new Date(d.latest.created_at).toLocaleString()} • VHS {d.latest.vhs} • ERS {d.latest.ers}</span>
              </li>
              <li className="flex flex-wrap items-center gap-2">
                <span className="text-on-surface-variant w-28">Most urgent</span>
                <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${BADGE_CLASS[d.most_urgent.priority]}`}>P{d.most_urgent.priority} {d.most_urgent.recommendation}</span>
                <span className="text-on-surface-variant text-xs">{new Date(d.most_urgent.created_at).toLocaleString()} • VHS {d.most_urgent.vhs} • ERS {d.most_urgent.ers}</span>
              </li>
            </ul>
            <details className="text-xs text-on-surface-variant">
              <summary className="cursor-pointer text-on-surface">Table view (per day)</summary>
              <table className="mt-2 w-full text-left font-mono">
                <thead>
                  <tr className="text-on-surface-variant"><th className="py-1">Date</th><th>Count</th><th>Avg VHS</th><th>Avg ERS</th><th>Most urgent</th></tr>
                </thead>
                <tbody>
                  {d.daily.map((r) => (
                    <tr key={r.date} className="text-on-surface border-t border-surface-container-high/60">
                      <td className="py-1">{r.date}</td><td>{r.count}</td><td>{r.vhs_mean}</td><td>{r.ers_mean}</td><td>P{r.most_urgent_priority}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </section>
        </>
      )}
    </div>
  );
}
