import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { getHealth, API_BASE } from '../api/caraApi';

// One shared view of whether the CARA API is reachable. Checked on load and every 30 s, so the top bar and every
// screen agree on "connected" vs "offline". When offline, screens use the labelled frontend simulation.
const ApiStatusContext = createContext(null);
const POLL_MS = 30000;

export function ApiStatusProvider({ children }) {
  const [state, setState] = useState({ status: 'checking', health: null, error: null, checkedAt: null });

  const check = useCallback(async () => {
    try {
      const health = await getHealth();
      setState({ status: 'online', health, error: null, checkedAt: new Date() });
    } catch (e) {
      setState({ status: 'offline', health: null, error: e.message, checkedAt: new Date() });
    }
  }, []);

  useEffect(() => {
    check();
    const id = setInterval(check, POLL_MS);
    return () => clearInterval(id);
  }, [check]);

  return <ApiStatusContext.Provider value={{ ...state, base: API_BASE, recheck: check }}>{children}</ApiStatusContext.Provider>;
}

export function useApiStatus() {
  const ctx = useContext(ApiStatusContext);
  if (!ctx) throw new Error('useApiStatus must be used inside ApiStatusProvider');
  return ctx;
}
