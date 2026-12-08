import { useEffect, useState } from 'react';
import { postDecision, decisionsAgree } from '../../api/caraApi';
import { useApiStatus } from '../../context/ApiStatusContext';
import StatusTag from '../common/StatusTag';

// Sends the same what-if inputs to the backend decision engine (POST /decision, cara_core) and shows whether it
// selects the same Table II outcome as the browser simulation. The browser result stays on screen either way; this
// is an independent cross-check, not a replacement.
export default function BackendCheck({ components, driverState, ersExact, frontendDecision }) {
  const { status } = useApiStatus();
  const [result, setResult] = useState({ state: 'idle' });

  const key = JSON.stringify({ components, driverState, ersExact });
  useEffect(() => {
    if (status !== 'online') {
      setResult({ state: 'idle' });
      return undefined;
    }
    const ctrl = new AbortController();
    setResult((r) => ({ ...r, state: 'loading' }));
    const t = setTimeout(async () => {
      try {
        const backend = await postDecision({ components, driverState, ers: ersExact }, { signal: ctrl.signal });
        setResult({ state: 'done', backend });
      } catch (e) {
        if (!ctrl.signal.aborted) setResult({ state: 'error', error: e.message });
      }
    }, 300); // wait until a slider stops moving
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, status]);

  const agree = result.state === 'done' ? decisionsAgree(frontendDecision, result.backend) : null;

  return (
    <section
      aria-live="polite"
      className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-md flex flex-col md:flex-row md:items-center gap-space-sm justify-between"
    >
      <div className="flex items-start gap-3">
        <span className="material-symbols-outlined text-primary text-[22px] shrink-0" aria-hidden="true">dns</span>
        <div className="flex flex-col gap-1 text-xs">
          <span className="text-on-surface font-semibold text-sm">Backend cross-check (Table II in cara_core)</span>
          {status !== 'online' && (
            <span className="text-on-surface-variant">
              The CARA API is not connected, so only the browser simulation is shown. Start the backend to compare.
            </span>
          )}
          {status === 'online' && result.state === 'loading' && <span className="text-on-surface-variant">Asking the backend…</span>}
          {result.state === 'error' && <span className="text-error">{result.error}</span>}
          {result.state === 'done' && (
            <span className="text-on-surface-variant">
              Backend selected <strong className="text-on-surface">P{result.backend.priority} {result.backend.recommendation}</strong>
              {' '}(VHS {result.backend.inputs.vhs}, ERS {result.backend.inputs.ers}). Because: {result.backend.because}.
            </span>
          )}
        </div>
      </div>
      <div className="flex items-center gap-2 shrink-0">
        {agree === true && (
          <span className="px-3 py-1 rounded-full bg-tertiary/15 text-tertiary border border-tertiary/40 text-xs font-semibold">
            Same result as the browser simulation
          </span>
        )}
        {agree === false && (
          <span role="alert" className="px-3 py-1 rounded-full bg-error-container text-on-error-container text-xs font-semibold">
            Mismatch: browser says P{frontendDecision.priority}, backend says P{result.backend.priority}
          </span>
        )}
        <StatusTag kind={status === 'online' ? 'backend' : 'simulated'} />
      </div>
    </section>
  );
}
