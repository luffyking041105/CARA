import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getInsights } from '../../api/caraApi';
import { useApiStatus } from '../../context/ApiStatusContext';
import { useLiveTwin } from '../../context/LiveTwinContext';
import TrendChart from '../insights/TrendChart';

// 30-day Vehicle Health Score trend from the signed-in driver's STORED assessments (GET /insights). It reloads when a
// new scenario arrives (it may just have been saved). With no stored history it says so; nothing is drawn from
// invented values.
export default function HealthTrendChart() {
  const { status } = useApiStatus();
  const { snapshot } = useLiveTwin();
  const [state, setState] = useState({ status: 'loading', points: [] });
  const stamp = snapshot?.created_utc;

  useEffect(() => {
    if (status !== 'online') {
      setState({ status: 'offline', points: [] });
      return undefined;
    }
    let cancelled = false;
    getInsights(30)
      .then((d) => !cancelled && setState({ status: 'done', points: d.points ?? [] }))
      .catch((e) => !cancelled && setState({ status: 'error', points: [], error: e.message }));
    return () => {
      cancelled = true;
    };
  }, [status, stamp]);

  return (
    <div className="xl:col-span-8 flex flex-col gap-3 bg-surface-container-low/80 backdrop-blur-md rounded-2xl p-6 lg:p-8 border border-surface-container-high/40 shadow-lg">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div className="flex flex-col">
          <h3 className="text-lg text-on-surface font-semibold">30-Day Vehicle Health Trend</h3>
          <span className="text-xs text-on-surface-variant">VHS of every assessment saved to your history (model outputs on demo records, not CAN data).</span>
        </div>
        <Link to="/insights" className="text-xs text-primary underline whitespace-nowrap">All journey insights</Link>
      </div>
      {state.status === 'loading' && <p className="text-xs text-on-surface-variant" role="status">Loading your history…</p>}
      {state.status === 'offline' && <p className="text-xs text-on-surface-variant">The CARA API is offline, so your stored history cannot be shown.</p>}
      {state.status === 'error' && <p className="text-xs text-error" role="alert">{state.error}</p>}
      {state.status === 'done' && state.points.length === 0 && (
        <p className="text-xs text-on-surface-variant">
          No stored assessments in the last 30 days. Turn on “Save CARA's assessments” in <Link to="/settings" className="underline text-primary">Settings</Link> and press New scenario.
        </p>
      )}
      {state.points.length > 0 && (
        <TrendChart points={state.points} valueKey="vhs" color="#00d4ff" label="Vehicle Health Score (VHS)" threshold={60} thresholdLabel="VHS < 60: Vehicle Service" />
      )}
    </div>
  );
}
