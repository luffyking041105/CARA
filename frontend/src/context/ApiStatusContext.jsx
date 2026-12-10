import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { getHealth, API_BASE } from '../api/caraApi';

// One shared view of whether the CARA API is reachable. Checked on load and every 30 s, so the top bar and every
// screen agree on "connected" vs "offline". When offline, screens use the labelled frontend simulation.
const ApiStatusContext = createContext(null);
const POLL_MS = 30000;

export function ApiStatusProvider({ children }) {
  const [state, setState] = useState({ status: 'checking', health: null, error: null, checkedAt: null });

  // One slow or failed check (a busy laptop) must not switch every screen to the simulation, which looks like the
  // scenario changed by itself: once online, it takes TWO failed checks in a row (checked again after 5 s) to go
  // offline.
  const failures = useRef(0);
  const retry = useRef(null);
  const wasOnline = useRef(false);
  const check = useCallback(async () => {
    clearTimeout(retry.current);
    try {
      const health = await getHealth();
      failures.current = 0;
      wasOnline.current = true;
      setState({ status: 'online', health, error: null, checkedAt: new Date() });
    } catch (e) {
      failures.current += 1;
      if (wasOnline.current && failures.current < 2) {
        retry.current = setTimeout(check, 5000); // keep showing "online" and look again soon
        return;
      }
      wasOnline.current = false;
      setState({ status: 'offline', health: null, error: e.message, checkedAt: new Date() });
    }
  }, []);

  useEffect(() => {
    check();
    const id = setInterval(check, POLL_MS);
    return () => {
      clearInterval(id);
      clearTimeout(retry.current);
    };
  }, [check]);

  return <ApiStatusContext.Provider value={{ ...state, base: API_BASE, recheck: check }}>{children}</ApiStatusContext.Provider>;
}

export function useApiStatus() {
  const ctx = useContext(ApiStatusContext);
  if (!ctx) throw new Error('useApiStatus must be used inside ApiStatusProvider');
  return ctx;
}
