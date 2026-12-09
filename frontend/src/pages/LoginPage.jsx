import { useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useApiStatus } from '../context/ApiStatusContext';
import caraLogo from '../assets/cara-logo-placeholder.svg';

// Sign-in with a login ID and password only (test accounts; no e-mail verification, no public sign-up).
export default function LoginPage() {
  const { signedIn, login } = useAuth();
  const api = useApiStatus();
  const navigate = useNavigate();
  const location = useLocation();
  const [loginId, setLoginId] = useState('');
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const back = location.state?.from && location.state.from !== '/login' ? location.state.from : '/';
  if (signedIn) return <Navigate to={back} replace />;

  const submit = async (e) => {
    e.preventDefault();
    if (!loginId.trim() || !password) {
      setError('Enter your login ID and password.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await login(loginId, password);
      navigate(back, { replace: true });
    } catch (err) {
      setError(err.status === 401 ? 'Wrong login ID or password.' : err.message);
      setBusy(false);
    }
  };

  const offline = api.status === 'offline';
  const input =
    'w-full rounded-xl bg-surface-container px-4 py-3 text-sm text-on-surface placeholder:text-on-surface-variant/60 border border-surface-container-highest focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/30';

  return (
    <main className="min-h-screen bg-surface flex items-center justify-center p-space-md">
      <div className="w-full max-w-md flex flex-col gap-space-lg">
        <div className="flex items-center gap-space-sm justify-center">
          <img alt="" className="h-10 w-auto" src={caraLogo} />
          <div className="flex flex-col">
            <span className="font-bold text-2xl uppercase tracking-wider text-on-surface">CARA</span>
            <span className="text-[10px] uppercase tracking-widest text-on-surface-variant/80">Digital Twin Cockpit</span>
          </div>
        </div>

        <form
          onSubmit={submit}
          noValidate
          className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-lg flex flex-col gap-space-md shadow-[0_12px_32px_-4px_rgba(0,0,0,0.45)]"
        >
          <div className="flex flex-col gap-1">
            <h1 className="text-xl text-on-surface font-semibold">Sign in</h1>
            <p className="text-xs text-on-surface-variant">Use your CARA login ID and password.</p>
          </div>

          <label className="flex flex-col gap-1.5">
            <span className="text-xs text-on-surface-variant font-medium">Login ID</span>
            <input
              className={input}
              value={loginId}
              onChange={(e) => setLoginId(e.target.value)}
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              autoFocus
              placeholder="e.g. testdriver"
            />
          </label>

          <label className="flex flex-col gap-1.5">
            <span className="text-xs text-on-surface-variant font-medium">Password</span>
            <div className="relative">
              <input
                className={`${input} pr-12`}
                type={show ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
              />
              <button
                type="button"
                onClick={() => setShow((v) => !v)}
                aria-label={show ? 'Hide password' : 'Show password'}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface"
              >
                <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{show ? 'visibility_off' : 'visibility'}</span>
              </button>
            </div>
          </label>

          {error && (
            <p role="alert" className="text-xs text-on-surface rounded-lg bg-error-container/30 border border-error/40 px-3 py-2">
              {error}
            </p>
          )}
          {offline && (
            <p role="status" className="text-xs text-on-surface-variant rounded-lg bg-surface-container px-3 py-2">
              The CARA API is not reachable, so sign-in cannot work yet. Start the backend, then{' '}
              <button type="button" className="underline text-primary" onClick={api.recheck}>check again</button>.
            </p>
          )}

          <button
            type="submit"
            disabled={busy || offline}
            className="w-full py-3 rounded-xl bg-primary-container text-on-primary-container font-semibold text-sm flex items-center justify-center gap-2 shadow-[0_0_14px_rgba(0,212,255,0.35)] hover:brightness-110 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {busy && <span className="material-symbols-outlined text-[18px] animate-spin" aria-hidden="true">progress_activity</span>}
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        <p className="text-[11px] text-on-surface-variant text-center leading-relaxed">
          Research prototype: test accounts only, created by the project team. CARA is advisory and does not diagnose.
        </p>
      </div>
    </main>
  );
}
