import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { getDemoRandom } from '../api/caraApi';
import { useApiStatus } from './ApiStatusContext';
import { useDriverState } from './DriverStateContext';
import { useAuth } from './AuthContext';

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
  // Signed-in drivers with "Save CARA's assessments" on (Settings) get every scenario saved to their own history.
  const { signedIn, settings, user } = useAuth();
  const saveRef = useRef(false);
  saveRef.current = signedIn && settings.auto_save;

  const setSnapshot = useCallback(
    (snap) => {
      setSnapshotState(snap);
      setError(null);
      if (snap?.driver?.reported_mood) setDriverState(snap.driver.reported_mood); // keeps the top bar in sync
    },
    [setDriverState],
  );

  // Only the NEWEST request may set the scenario: a slower, older request (e.g. the automatic first load) must never
  // replace the scenario CARA has just started talking about.
  const latest = useRef(0);
  // Loads a scenario and returns it (throws on failure). The voice guide uses this so it talks about exactly what
  // the screens show.
  const assess = useCallback(
    async (opts = {}) => {
      const id = ++latest.current;
      setLoading(true);
      setError(null);
      try {
        const snap = await getDemoRandom({ store: saveRef.current, ...opts });
        if (id === latest.current) {
          setSnapshot(snap);
          setMode('backend');
        }
        return snap;
      } catch (e) {
        if (id === latest.current) setError(e.message);
        throw e;
      } finally {
        if (id === latest.current) setLoading(false);
      }
    },
    [setSnapshot],
  );
  const load = useCallback((opts) => assess(opts).catch(() => null), [assess]);

  const newScenario = useCallback(() => load({ source: 'button' }), [load]);
  // Re-check the SAME scenario with the mood the driver reports (self-report; the rules decide again).
  const reportMood = useCallback(
    (mood) => load({ seed: snapshot?.scenario?.seed, reportedMood: mood, source: 'mood' }),
    [load, snapshot],
  );

  // A new driver signing in starts from a fresh scenario (not the previous driver's).
  const userId = user?.id ?? null;
  const lastUser = useRef(userId);
  useEffect(() => {
    if (lastUser.current !== userId) {
      lastUser.current = userId;
      tried.current = false;
      setSnapshotState(null);
    }
  }, [userId]);

  useEffect(() => {
    if (!signedIn) return;
    if (status === 'online' && !snapshot && !tried.current) {
      tried.current = true;
      load({ store: false, source: 'auto' }); // the automatic first scenario of a page load is not saved; ones the driver asks for are
    }
  }, [status, snapshot, load, signedIn]);

  const online = status === 'online';
  const live = online && mode === 'backend' && snapshot ? snapshot : null;

  const value = useMemo(
    () => ({ live, snapshot, mode, setMode, online, loading, error, newScenario, reportMood, setSnapshot, assess }),
    [live, snapshot, mode, online, loading, error, newScenario, reportMood, setSnapshot, assess],
  );
  return <LiveTwinContext.Provider value={value}>{children}</LiveTwinContext.Provider>;
}

export function useLiveTwin() {
  const ctx = useContext(LiveTwinContext);
  if (!ctx) throw new Error('useLiveTwin must be used inside <LiveTwinProvider>');
  return ctx;
}
