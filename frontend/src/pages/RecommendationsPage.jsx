import { useCallback, useEffect, useRef, useState } from 'react';
import { getAssessment, getDemoSnapshot, listAssessments } from '../api/caraApi';
import { useApiStatus } from '../context/ApiStatusContext';
import { useAuth } from '../context/AuthContext';
import StatusTag from '../components/common/StatusTag';
import LiveAssessmentForm, { DEFAULT_DEMO_PARAMS } from '../components/recommendations/LiveAssessmentForm';
import AssessmentResult from '../components/recommendations/AssessmentResult';
import AssessmentHistory from '../components/recommendations/AssessmentHistory';

// Recommendations from the REAL backend: all three twins (trained models), then the deterministic Table II engine.
// Nothing on this screen is simulated in the browser. If the API is offline, the screen says so and shows nothing
// invented in its place.
export default function RecommendationsPage() {
  const api = useApiStatus();
  const online = api.status === 'online';
  const storageOn = online && api.health?.storage_configured;

  const [params, setParams] = useState(DEFAULT_DEMO_PARAMS);
  // Defaults come from the driver's Settings (explanation on/off, save to history on/off).
  const { settings, profile } = useAuth();
  const [explain, setExplain] = useState(settings.explain_default);
  const [store, setStore] = useState(settings.auto_save);
  const profileLoaded = !!profile;
  useEffect(() => {
    if (profileLoaded) {
      setExplain(settings.explain_default);
      setStore(settings.auto_save);
    }
  }, [profileLoaded, settings.explain_default, settings.auto_save]);
  const [run, setRun] = useState({ state: 'idle' }); // the result being shown
  const [history, setHistory] = useState({ state: 'idle', rows: [] });
  const runCtrl = useRef(null);

  const loadHistory = useCallback(async () => {
    setHistory((h) => ({ ...h, state: 'loading' }));
    try {
      setHistory({ state: 'done', rows: await listAssessments(20) });
    } catch (e) {
      setHistory({ state: 'error', rows: [], error: e.message });
    }
  }, []);

  useEffect(() => {
    if (storageOn) loadHistory();
  }, [storageOn, loadHistory]);

  useEffect(() => () => runCtrl.current?.abort(), []);

  const runAssessment = async () => {
    runCtrl.current?.abort();
    const ctrl = new AbortController();
    runCtrl.current = ctrl;
    setRun({ state: 'loading' });
    try {
      const snapshot = await getDemoSnapshot(params, { explain, store: store && storageOn, signal: ctrl.signal });
      setRun({ state: 'done', snapshot });
      if (snapshot.storage?.stored) loadHistory();
    } catch (e) {
      if (!ctrl.signal.aborted) setRun({ state: 'error', error: e.message });
    }
  };

  const openStored = async (id) => {
    runCtrl.current?.abort();
    setRun({ state: 'loading', storedId: id });
    try {
      const row = await getAssessment(id);
      setRun({ state: 'done', snapshot: row.snapshot, meta: row, storedId: id });
    } catch (e) {
      setRun({ state: 'error', error: e.message });
    }
  };

  return (
    <div className="flex flex-col w-full gap-space-xl max-w-7xl mx-auto pb-12">
      <section className="flex flex-col gap-2 pb-2 border-b border-surface-container-high/60 max-w-3xl">
        <div className="flex flex-wrap items-center gap-2 text-primary text-xs uppercase tracking-widest font-semibold">
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">shield</span>
          <span>Backend assessment • trained models + Table II</span>
          <StatusTag kind={online ? 'backend' : 'not-implemented'}>{online ? null : 'API offline'}</StatusTag>
        </div>
        <h1 className="text-3xl lg:text-4xl text-on-surface font-semibold tracking-tight">Recommendations</h1>
        <p className="text-on-surface-variant text-sm">
          Runs a full CARA assessment on the backend: the vehicle twin predicts component health with the trained models from real
          public records (NASA engine and battery data, a recorded VED trip) and a labelled synthetic wear set; the driver twin uses
          your self-reported inputs; the environment twin computes the ERS. The deterministic Table II rules then choose the
          recommendation. The optional explanation only re-words that choice.
        </p>
      </section>

      {!online && (
        <div role="status" className="rounded-2xl border border-error/40 bg-error-container/20 p-space-md text-sm text-on-surface flex flex-col gap-2">
          <strong>{api.status === 'checking' ? 'Checking the CARA API…' : 'The CARA API is not reachable.'}</strong>
          {api.status === 'offline' && (
            <>
              <span className="text-xs text-on-surface-variant">{api.error}</span>
              <span className="text-xs text-on-surface-variant">
                Start it from the repository root: <code className="font-mono text-on-surface">uvicorn app.main:app --app-dir backend --port 8000</code>,
                then <button type="button" className="underline text-primary" onClick={api.recheck}>check again</button>. The other screens keep
                working with the labelled browser simulation.
              </span>
            </>
          )}
        </div>
      )}

      <section className="grid grid-cols-1 xl:grid-cols-12 gap-space-lg items-start">
        <div className="xl:col-span-5">
          <LiveAssessmentForm
            params={params}
            setParams={setParams}
            explain={explain}
            setExplain={setExplain}
            store={store && storageOn}
            setStore={storageOn ? setStore : () => {}}
            onRun={runAssessment}
            running={run.state === 'loading'}
            disabled={!online}
          />
          {online && !storageOn && (
            <p className="mt-2 text-[11px] text-on-surface-variant">Saving is off: storage is not configured on the server.</p>
          )}
        </div>
        <div className="xl:col-span-7 flex flex-col gap-space-lg">
          {run.state === 'idle' && (
            <p className="rounded-2xl border border-dashed border-surface-container-highest p-space-lg text-sm text-on-surface-variant">
              Choose the inputs and run an assessment, or open one from the history below.
            </p>
          )}
          {run.state === 'loading' && (
            <p className="rounded-2xl bg-surface-container-low p-space-lg text-sm text-on-surface-variant" role="status">
              Working… {explain && !run.storedId ? 'The explanation can take up to a minute the first time the language model loads.' : ''}
            </p>
          )}
          {run.state === 'error' && (
            <p role="alert" className="rounded-2xl bg-error-container/30 border border-error/40 p-space-lg text-sm text-on-surface">
              {run.error}
            </p>
          )}
          {run.state === 'done' && <AssessmentResult key={run.storedId ?? run.snapshot.created_utc} snapshot={run.snapshot} meta={run.meta} />}

          {storageOn && (
            <AssessmentHistory
              rows={history.rows}
              state={history.state}
              error={history.error}
              onOpen={openStored}
              onRefresh={loadHistory}
              selectedId={run.storedId}
            />
          )}
        </div>
      </section>
    </div>
  );
}
