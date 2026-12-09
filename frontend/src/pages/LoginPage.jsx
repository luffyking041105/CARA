import { useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useApiStatus } from '../context/ApiStatusContext';
import caraLogo from '../assets/cara-logo.svg';

// Sign in, or create a new account, with a login ID and password only (research prototype: no e-mail verification).
const LOGIN_ID_RE = /^[a-z0-9][a-z0-9._-]{2,31}$/;
const input =
  'w-full rounded-xl bg-surface-container px-4 py-3 text-sm text-on-surface placeholder:text-on-surface-variant/60 border border-surface-container-highest focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/30';

function PasswordInput({ value, onChange, autoComplete, show, setShow, id }) {
  return (
    <div className="relative">
      <input id={id} className={`${input} pr-12`} type={show ? 'text' : 'password'} value={value} onChange={onChange} autoComplete={autoComplete} />
      <button
        type="button"
        onClick={() => setShow((v) => !v)}
        aria-label={show ? 'Hide password' : 'Show password'}
        className="absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface"
      >
        <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{show ? 'visibility_off' : 'visibility'}</span>
      </button>
    </div>
  );
}

// Plain-language problems with a new account's inputs, checked before anything is sent.
export function signupProblem({ loginId, password, confirm }) {
  const id = loginId.trim().toLowerCase();
  if (!LOGIN_ID_RE.test(id)) return 'Login ID: 3-32 characters, starting with a letter or digit; only letters, digits, dot, dash or underscore.';
  if (password.length < 8) return 'Password must be at least 8 characters.';
  if (password.length > 72) return 'Password must be at most 72 characters.';
  if (password !== confirm) return 'The two passwords do not match.';
  return null;
}

export default function LoginPage() {
  const { signedIn, login, register } = useAuth();
  const api = useApiStatus();
  const navigate = useNavigate();
  const location = useLocation();
  const [mode, setMode] = useState('signin'); // 'signin' | 'signup'
  const [loginId, setLoginId] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const back = location.state?.from && location.state.from !== '/login' ? location.state.from : '/';
  if (signedIn) return <Navigate to={mode === 'signup' ? '/profile' : back} replace />;

  const signup = mode === 'signup';
  const switchMode = (m) => {
    setMode(m);
    setError(null);
    setPassword('');
    setConfirm('');
  };

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    if (signup) {
      const problem = signupProblem({ loginId, password, confirm });
      if (problem) return setError(problem);
    } else if (!loginId.trim() || !password) {
      return setError('Enter your login ID and password.');
    }
    setBusy(true);
    try {
      if (signup) {
        await register({ loginId, password, displayName });
        navigate('/profile', { replace: true }); // new drivers land on their profile to add a photo
      } else {
        await login(loginId, password);
        navigate(back, { replace: true });
      }
    } catch (err) {
      setError(!signup && err.status === 401 ? 'Wrong login ID or password.' : err.message.replace(/^API error \d+: /, ''));
      setBusy(false);
    }
  };

  const offline = api.status === 'offline';
  const tab = (m, label) => (
    <button
      type="button"
      role="tab"
      aria-selected={mode === m}
      onClick={() => switchMode(m)}
      className={`flex-1 py-2 rounded-lg text-sm font-semibold transition-colors ${mode === m ? 'bg-surface-container-high text-on-surface' : 'text-on-surface-variant hover:text-on-surface'}`}
    >
      {label}
    </button>
  );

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
          <div role="tablist" aria-label="Sign in or create an account" className="flex gap-1 p-1 rounded-xl bg-surface-container">
            {tab('signin', 'Sign in')}
            {tab('signup', 'Create account')}
          </div>

          <div className="flex flex-col gap-1">
            <h1 className="text-xl text-on-surface font-semibold">{signup ? 'Create your CARA account' : 'Sign in'}</h1>
            <p className="text-xs text-on-surface-variant">
              {signup ? 'Choose a login ID and password. No e-mail needed.' : 'Use your CARA login ID and password.'}
            </p>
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
              maxLength={32}
              placeholder={signup ? 'e.g. asha_k' : 'e.g. testdriver'}
            />
            {signup && <span className="text-[11px] text-on-surface-variant">3-32 characters: letters, digits, dot, dash or underscore. Not case-sensitive.</span>}
          </label>

          {signup && (
            <label className="flex flex-col gap-1.5">
              <span className="text-xs text-on-surface-variant font-medium">Your name (optional)</span>
              <input className={input} value={displayName} onChange={(e) => setDisplayName(e.target.value)} autoComplete="name" maxLength={60} placeholder="Shown in the app" />
            </label>
          )}

          <label className="flex flex-col gap-1.5">
            <span className="text-xs text-on-surface-variant font-medium">Password{signup ? ' (at least 8 characters)' : ''}</span>
            <PasswordInput value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={signup ? 'new-password' : 'current-password'} show={show} setShow={setShow} />
          </label>

          {signup && (
            <label className="flex flex-col gap-1.5">
              <span className="text-xs text-on-surface-variant font-medium">Confirm password</span>
              <PasswordInput value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" show={show} setShow={setShow} />
            </label>
          )}

          {error && (
            <p role="alert" className="text-xs text-on-surface rounded-lg bg-error-container/30 border border-error/40 px-3 py-2">
              {error}
            </p>
          )}
          {offline && (
            <p role="status" className="text-xs text-on-surface-variant rounded-lg bg-surface-container px-3 py-2">
              The CARA API is not reachable, so {signup ? 'accounts cannot be created' : 'sign-in cannot work'} yet. Start the backend, then{' '}
              <button type="button" className="underline text-primary" onClick={api.recheck}>check again</button>.
            </p>
          )}

          <button
            type="submit"
            disabled={busy || offline}
            className="w-full py-3 rounded-xl bg-primary-container text-on-primary-container font-semibold text-sm flex items-center justify-center gap-2 shadow-[0_0_14px_rgba(0,212,255,0.35)] hover:brightness-110 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {busy && <span className="material-symbols-outlined text-[18px] animate-spin" aria-hidden="true">progress_activity</span>}
            {busy ? (signup ? 'Creating account…' : 'Signing in…') : signup ? 'Create account' : 'Sign in'}
          </button>

          <p className="text-xs text-on-surface-variant text-center">
            {signup ? 'Already have an account? ' : 'New to CARA? '}
            <button type="button" className="text-primary underline font-medium" onClick={() => switchMode(signup ? 'signin' : 'signup')}>
              {signup ? 'Sign in' : 'Create an account'}
            </button>
          </p>
        </form>

        <p className="text-[11px] text-on-surface-variant text-center leading-relaxed">
          Research prototype: accounts need no e-mail, so a forgotten password cannot be reset by e-mail. You can change it
          in your profile while signed in. CARA is advisory and does not diagnose.
        </p>
      </div>
    </main>
  );
}
