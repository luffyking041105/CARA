import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { configureAuth, deleteAvatar, getMe, postChangePassword, postLogin, postLogout, postRefresh, postRegister, putAvatar, putMe } from '../api/caraApi';

// Who is signed in, and their profile (display name, vehicle name, avatar photo, settings).
//
// Passwords are checked by Supabase Auth through the CARA API; the browser keeps only the session tokens, in
// localStorage, so a reload does not sign the driver out. Access tokens last one hour and are refreshed automatically
// shortly before they expire. If the API says a session is no longer valid, the driver is signed out.
const AuthContext = createContext(null);
const KEY = 'cara.session';

// Defaults until the profile has loaded (same values as the backend's ProfileSettings).
export const DEFAULT_SETTINGS = {
  voice_replies: true,
  voice_name: null,
  voice_rate: 0.95,
  voice_pitch: 1.12,
  auto_save: true,
  explain_default: true,
  notify_min_priority: 4,
};

function readSession() {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) || 'null');
    return s?.access_token && s?.refresh_token && s?.user?.id ? s : null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }) {
  const [session, setSessionState] = useState(readSession);
  const [profile, setProfile] = useState(null);
  const [profileError, setProfileError] = useState(null);
  const sessionRef = useRef(session);
  const refreshing = useRef(null);
  // True after the driver pressed Sign out: the next sign-in starts at the Overview, not at the page they left
  // (which may belong to the previous driver). An expired session still returns the driver to where they were.
  const signedOutByUser = useRef(false);

  const setSession = useCallback((s) => {
    sessionRef.current = s;
    setSessionState(s);
    if (s) localStorage.setItem(KEY, JSON.stringify(s));
    else localStorage.removeItem(KEY);
  }, []);

  const signOutLocal = useCallback(() => {
    setSession(null);
    setProfile(null);
  }, [setSession]);

  // The access token for the next request; refreshed first when it expires within a minute.
  const getToken = useCallback(async () => {
    const s = sessionRef.current;
    if (!s) return null;
    if (s.expires_at * 1000 - Date.now() > 60_000) return s.access_token;
    if (!refreshing.current) {
      refreshing.current = postRefresh(s.refresh_token)
        .then((ns) => {
          setSession(ns);
          return ns.access_token;
        })
        .catch((e) => {
          if (e.status === 401) signOutLocal();
          throw e;
        })
        .finally(() => {
          refreshing.current = null;
        });
    }
    return refreshing.current;
  }, [setSession, signOutLocal]);

  useEffect(() => {
    configureAuth({ getToken, onUnauthorized: signOutLocal });
  }, [getToken, signOutLocal]);

  const loadProfile = useCallback(async () => {
    try {
      setProfile(await getMe());
      setProfileError(null);
    } catch (e) {
      setProfileError(e.message);
    }
  }, []);

  const userId = session?.user?.id;
  useEffect(() => {
    if (userId) loadProfile();
  }, [userId, loadProfile]);

  const login = useCallback(
    async (loginId, password) => {
      const s = await postLogin(loginId.trim(), password);
      signedOutByUser.current = false;
      setSession(s);
      return s;
    },
    [setSession],
  );

  // New account (login ID + password, no e-mail verification); the driver is signed in straight away.
  const register = useCallback(
    async ({ loginId, password, displayName }) => {
      const s = await postRegister({ loginId: loginId.trim().toLowerCase(), password, displayName: displayName?.trim() });
      signedOutByUser.current = false;
      setSession(s);
      return s;
    },
    [setSession],
  );

  // The current password is checked on the server; the new session it returns replaces the old one.
  const changePassword = useCallback(
    async (currentPassword, newPassword) => {
      const s = await postChangePassword({ currentPassword, newPassword });
      setSession(s);
      return s;
    },
    [setSession],
  );

  const logout = useCallback(async () => {
    const s = sessionRef.current;
    signedOutByUser.current = true;
    signOutLocal();
    if (s) await postLogout(s.access_token);
  }, [signOutLocal]);

  const updateProfile = useCallback(async (fields) => {
    const p = await putMe(fields);
    setProfile(p);
    return p;
  }, []);
  const saveSettings = useCallback(
    (changes) => updateProfile({ settings: { ...DEFAULT_SETTINGS, ...(profile?.settings ?? {}), ...changes } }),
    [updateProfile, profile],
  );
  const uploadAvatar = useCallback(async (dataUrl) => {
    const p = await putAvatar(dataUrl);
    setProfile(p);
    return p;
  }, []);
  const removeAvatar = useCallback(async () => {
    const p = await deleteAvatar();
    setProfile(p);
    return p;
  }, []);

  const value = useMemo(() => {
    const loginId = session?.user?.login_id ?? null;
    return {
      session,
      user: session?.user ?? null,
      signedIn: !!session,
      profile,
      profileError,
      settings: { ...DEFAULT_SETTINGS, ...(profile?.settings ?? {}) },
      displayName: profile?.display_name || loginId || 'Driver',
      vehicleName: profile?.vehicle_name || 'CARA Demo EV',
      avatarUrl: profile?.avatar_data_url || null,
      wasSignedOutByUser: () => signedOutByUser.current,
      login,
      register,
      changePassword,
      logout,
      reloadProfile: loadProfile,
      updateProfile,
      saveSettings,
      uploadAvatar,
      removeAvatar,
    };
  }, [session, profile, profileError, login, register, changePassword, logout, loadProfile, updateProfile, saveSettings, uploadAvatar, removeAvatar]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}
