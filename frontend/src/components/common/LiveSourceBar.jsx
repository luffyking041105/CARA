import { Link } from 'react-router-dom';
import { useLiveTwin } from '../../context/LiveTwinContext';
import StatusTag from './StatusTag';

// One line at the top of each twin screen: where the numbers come from, and controls to change it.
// `backendNote` says which parts of THIS screen come from the backend (the rest keeps its own labels).
export default function LiveSourceBar({ backendNote }) {
  const { live, snapshot, mode, setMode, online, loading, error, newScenario } = useLiveTwin();
  return (
    <section
      aria-label="Data source"
      className="rounded-xl bg-surface-container-low/80 border border-surface-container-high/60 px-space-md py-2.5 flex flex-col lg:flex-row lg:items-center justify-between gap-2 text-xs"
    >
      <div className="flex flex-wrap items-center gap-2 min-w-0">
        <span className="material-symbols-outlined text-primary text-[18px]" aria-hidden="true">{live ? 'dns' : 'science'}</span>
        {live ? (
          <>
            <StatusTag kind="backend" />
            <span className="text-on-surface font-semibold">Random test scenario • seed {live.scenario?.seed ?? '–'}</span>
            <span className="text-on-surface-variant">{backendNote}</span>
          </>
        ) : (
          <>
            <StatusTag kind="simulated" />
            <span className="text-on-surface-variant">
              {!online
                ? 'The CARA API is offline, so this screen shows the browser simulation with illustrative values.'
                : loading
                  ? 'Loading a backend scenario…'
                  : 'Browser simulation with illustrative values (switch to the backend to see model outputs).'}
            </span>
          </>
        )}
        {error && <span className="text-error">{error}</span>}
      </div>
      <div className="flex flex-wrap items-center gap-2 shrink-0">
        {online && (
          <button
            type="button"
            onClick={newScenario}
            disabled={loading}
            className="px-3 py-1.5 rounded-lg bg-primary-container text-on-primary-container font-semibold flex items-center gap-1 disabled:opacity-50 hover:brightness-110"
          >
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">shuffle</span>
            {loading ? 'Assessing…' : 'New random scenario'}
          </button>
        )}
        {online && snapshot && (
          <button
            type="button"
            onClick={() => setMode(mode === 'backend' ? 'simulation' : 'backend')}
            aria-pressed={mode === 'simulation'}
            className="px-3 py-1.5 rounded-lg bg-surface-container-high text-on-surface font-semibold hover:bg-surface-bright"
          >
            {mode === 'backend' ? 'Show browser simulation' : 'Show backend scenario'}
          </button>
        )}
        {live && (
          <Link to="/assistant" className="px-3 py-1.5 rounded-lg text-primary font-semibold hover:underline">
            Talk to CARA about it
          </Link>
        )}
      </div>
    </section>
  );
}
