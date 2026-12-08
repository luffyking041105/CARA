import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { getDemoRandom } from '../api/caraApi';
import { useApiStatus } from './ApiStatusContext';
import { useDriverState } from './DriverStateContext';

// The CURRENT BACKEND SCENARIO shared by Overview, Vehicle, Driver and Environment Twin screens and the Assistant.
//   mode 'backend'     -> screens show the backend snapshot (trained models + Table II), labelled as such
//   mode 'simulation'  -> screens show the original browser simulation (also used automatically when the API is offline)
// A random scenario is loaded when the API comes online. The Assistant publishes its scenario here too, so every
// screen shows the same situation CARA is talking about.
const LiveTwinContext = createContext(null);

export function LiveTwinProvider({ children }) {
  const { status } = useApiStatus();
  const { setDriverState } = useDriverState();
  const [mode, setMode] = useState('backend');
  const [snapshot, setSnapshotState] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const tried = useRef(false);

  const setSnapshot = useCallback(
    (snap) => {
      setSnapshotState(snap);
      setError(null);
      if (snap?.driver?.reported_mood) setDriverState(snap.driver.reported_mood); // keeps the top bar in sync
    },
    [setDriverState],
  );

  const load = useCallback(
    async (opts = {}) => {
      setLoading(true);
      setError(null);
      try {
        setSnapshot(await getDemoRandom(opts));
        setMode('backend');
      } catch (e) {
        setError(e.message);
      } finally {
        setLoading(false);
      }
    },
    [setSnapshot],
  );

  const newScenario = useCallback(() => load(), [load]);
  // Re-check the SAME scenario with the mood the driver reports (self-report; the rules decide again).
  const reportMood = useCallback(
    (mood) => load({ seed: snapshot?.scenario?.seed, reportedMood: mood }),
    [load, snapshot],
  );

  useEffect(() => {
    if (status === 'online' && !snapshot && !tried.current) {
      tried.current = true;
      load();
    }
  }, [status, snapshot, load]);

  const online = status === 'online';
  const live = online && mode === 'backend' && snapshot ? snapshot : null;

  const value = useMemo(
    () => ({ live, snapshot, mode, setMode, online, loading, error, newScenario, reportMood, setSnapshot }),
    [live, snapshot, mode, online, loading, error, newScenario, reportMood, setSnapshot],
  );
  return <LiveTwinContext.Provider value={value}>{children}</LiveTwinContext.Provider>;
}

export function useLiveTwin() {
  const ctx = useContext(LiveTwinContext);
  if (!ctx) throw new Error('useLiveTwin must be used inside <LiveTwinProvider>');
  return ctx;
}
