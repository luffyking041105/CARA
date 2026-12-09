import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { driverStateLabel, useDriverState } from '../../context/DriverStateContext';
import { useAuth } from '../../context/AuthContext';
import DriverAvatar from '../common/DriverAvatar';
import { BADGE_CLASS } from '../../utils/decisionRules';
import { useApiStatus } from '../../context/ApiStatusContext';
import { useCaraVoice } from '../../context/CaraVoiceContext';
import { useLiveTwin } from '../../context/LiveTwinContext';

// Live status of the CARA API. The text (not only the colour) says the state.
function ApiStatusChip() {
  const { status, health, error, base, recheck } = useApiStatus();
  const llm = health?.llm;
  const view = {
    checking: { dot: 'bg-outline', text: 'API: checking…' },
    online: {
      dot: health?.status === 'ok' ? 'bg-tertiary shadow-[0_0_8px_rgba(106,247,186,0.6)]' : 'bg-secondary',
      text: health?.status === 'ok' ? 'API connected' : 'API degraded',
    },
    offline: { dot: 'bg-error', text: 'API offline: simulation only' },
  }[status];
  const title =
    status === 'online'
      ? `${base} • ${health.models_loaded.length} models loaded • storage ${health.storage_configured ? 'on' : 'off'} • LLM ${
          llm?.enabled && llm?.reachable ? llm.model : 'unavailable'
        }. Click to re-check.`
      : `${error ?? 'Checking'} Click to re-check.`;
  return (
    <button
      type="button"
      onClick={recheck}
      title={title}
      className="hidden md:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-surface-container-low whitespace-nowrap hover:bg-surface-container"
    >
      <span className={`h-2 w-2 rounded-full ${view.dot}`} aria-hidden="true"></span>
      <span className="text-xs text-on-surface font-medium">{view.text}</span>
    </button>
  );
}

// START for CARA's voice guide, on every screen. Before: "START CARA" (welcome + a new random scenario). While CARA
// runs: "NEW SCENARIO". The round corner indicator then shows listening / speaking and has the stop button.
function StartCaraPill() {
  const { status } = useApiStatus();
  const voice = useCaraVoice();
  const { loading } = useLiveTwin();
  const online = status === 'online';
  const label = loading && voice.active ? 'Assessing…' : voice.active ? 'New scenario' : 'Start CARA';
  return (
    <button
      type="button"
      onClick={voice.start}
      disabled={!online || (loading && voice.active)}
      title={online ? (voice.active ? 'CARA assesses a new random scenario' : 'CARA welcomes you, assesses a random scenario and talks with you') : 'Start the CARA API first'}
      className="flex items-center gap-1.5 pl-1.5 pr-3.5 py-1 rounded-full bg-primary-container text-on-primary-container font-semibold text-xs uppercase tracking-wider whitespace-nowrap shadow-[0_0_14px_rgba(0,212,255,0.35)] hover:shadow-[0_0_20px_rgba(0,212,255,0.55)] hover:brightness-110 active:scale-[0.97] transition-all disabled:opacity-50 disabled:cursor-not-allowed"
    >
      <span className="w-6 h-6 rounded-full bg-on-primary-container/15 flex items-center justify-center">
        <span className={`material-symbols-outlined text-[16px] ${loading && voice.active ? 'animate-spin' : ''}`} aria-hidden="true">
          {loading && voice.active ? 'progress_activity' : voice.active ? 'shuffle' : 'power_settings_new'}
        </span>
      </span>
      {label}
    </button>
  );
}

// Closes a pop-up on Escape (focus back to its button) or on a click outside it.
function useDismiss(open, setOpen, buttonRef, panelRef) {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') { setOpen(false); buttonRef.current?.focus(); }
    };
    const onPointer = (e) => {
      if (!panelRef.current?.contains(e.target) && !buttonRef.current?.contains(e.target)) setOpen(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onPointer);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onPointer);
    };
  }, [open, setOpen, buttonRef, panelRef]);
}

// Notifications are the assessments CARA has made in this session whose recommendation is at least as urgent as the
// driver's setting (Settings -> Notifications). They are real results of the decision engine, not samples.
function useAssessmentNotifications() {
  const { snapshot } = useLiveTwin();
  const { settings } = useAuth();
  const [items, setItems] = useState([]);
  const [unread, setUnread] = useState(0);
  const seen = useRef(new Set());
  const minPriority = settings.notify_min_priority;
  useEffect(() => {
    const d = snapshot?.decision;
    if (!d) return;
    const id = `${snapshot.created_utc}-${snapshot.scenario?.seed ?? ''}-${d.priority}`;
    if (seen.current.has(id)) return;
    seen.current.add(id);
    if (d.priority > minPriority) return;
    setItems((list) => [
      { id, at: new Date(), priority: d.priority, recommendation: d.recommendation, because: d.because, seed: snapshot.scenario?.seed },
      ...list,
    ].slice(0, 20));
    setUnread((n) => n + 1);
  }, [snapshot, minPriority]);
  return { items, unread, markRead: () => setUnread(0), clear: () => { setItems([]); setUnread(0); } };
}

function LiveClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 30000);
    return () => clearInterval(id);
  }, []);
  return (
    <div className="hidden xl:flex items-center gap-space-xs text-on-surface-variant text-xs tracking-wide whitespace-nowrap">
      <span className="material-symbols-outlined text-[16px]" aria-hidden="true">schedule</span>
      <time dateTime={now.toISOString()}>{now.toLocaleString([], { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' })}</time>
    </div>
  );
}

function ProfileMenu() {
  const { displayName, vehicleName, user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const buttonRef = useRef(null);
  const panelRef = useRef(null);
  useDismiss(open, setOpen, buttonRef, panelRef);
  const item = 'flex items-center gap-2 px-3 py-2 rounded-lg text-sm text-on-surface hover:bg-surface-container w-full text-left';
  const signOut = async () => {
    setOpen(false);
    await logout();
    navigate('/login', { replace: true });
  };
  return (
    <div className="relative pl-2">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls="profile-menu"
        aria-label={`Account menu for ${displayName}`}
        className="flex items-center gap-1 rounded-full p-0.5 pr-1 hover:bg-surface-container transition-colors"
      >
        <DriverAvatar className="w-8 h-8" />
        <span aria-hidden="true" className={`material-symbols-outlined text-on-surface-variant text-[18px] transition-transform ${open ? 'rotate-180' : ''}`}>
          arrow_drop_down
        </span>
      </button>
      {open && (
        <div
          ref={panelRef}
          id="profile-menu"
          role="menu"
          className="absolute right-0 top-full mt-2 w-64 max-w-[calc(100vw-2rem)] p-2 rounded-xl bg-surface-container-low border border-white/10 shadow-2xl"
        >
          <div className="flex items-center gap-3 px-3 py-2 mb-1 border-b border-surface-container-high">
            <DriverAvatar className="w-10 h-10" />
            <div className="flex flex-col min-w-0">
              <span className="text-sm text-on-surface font-semibold truncate">{displayName}</span>
              <span className="text-[11px] text-on-surface-variant truncate">@{user?.login_id} • {vehicleName}</span>
            </div>
          </div>
          <Link role="menuitem" to="/profile" className={item} onClick={() => setOpen(false)}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">account_circle</span>Profile & photo
          </Link>
          <Link role="menuitem" to="/insights" className={item} onClick={() => setOpen(false)}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">insights</span>Journey insights
          </Link>
          <Link role="menuitem" to="/settings" className={item} onClick={() => setOpen(false)}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">settings</span>Settings
          </Link>
          <button role="menuitem" type="button" className={`${item} text-error`} onClick={signOut}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">logout</span>Sign out
          </button>
        </div>
      )}
    </div>
  );
}

// Ported from the Stitch export. Additions: hamburger button + responsive left offset + notifications + account menu.
export default function Topbar({ onMenu = () => {}, menuOpen = false, menuButtonRef }) {
  const [notifOpen, setNotifOpen] = useState(false);
  const bellRef = useRef(null);
  const panelRef = useRef(null);
  const { driverState } = useDriverState();
  const { vehicleName } = useAuth();
  const notes = useAssessmentNotifications();
  useDismiss(notifOpen, setNotifOpen, bellRef, panelRef);

  const toggleNotifications = () => {
    setNotifOpen((open) => !open);
    notes.markRead();
  };

  return (
    <header className="fixed top-0 left-0 lg:left-72 right-0 h-16 bg-surface/85 backdrop-blur-xl z-40 px-space-md sm:px-space-lg gap-2 flex items-center justify-between shadow-[0_1px_8px_rgba(0,0,0,0.04)]">
      <div className="flex items-center gap-space-sm sm:gap-space-md min-w-0">
      <button
        ref={menuButtonRef}
        onClick={onMenu}
        aria-label="Open navigation"
        aria-expanded={menuOpen}
        aria-controls="app-sidebar"
        className="lg:hidden p-2 max-sm:p-2.5 -ml-1 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container transition-colors"
      >
        <span className="material-symbols-outlined text-[22px]" aria-hidden="true">menu</span>
      </button>
        <div className="hidden sm:flex items-center gap-space-xs px-3 py-1.5 rounded-lg bg-surface-container-low shrink-0 max-w-[14rem]">
          <span className="material-symbols-outlined text-primary text-[18px]" aria-hidden="true">electric_car</span>
          <span className="text-xs text-on-surface tracking-wider font-semibold uppercase truncate">{vehicleName}</span>
        </div>
        <ApiStatusChip />
        <StartCaraPill />
        <div className="hidden 2xl:flex items-center px-3 py-1 rounded-full bg-surface-container-high/60">
          <span className="text-[11px] text-primary tracking-wider uppercase font-semibold">Demo / Research Sandbox Mode</span>
        </div>
      </div>

      <div className="flex items-center gap-space-md">
        <LiveClock />
        <div className="hidden md:flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-container-low">
          <span className="h-2 w-2 rounded-full bg-primary"></span>
          <span className="text-xs text-on-surface font-medium whitespace-nowrap">Driver State: {driverStateLabel(driverState)}</span>
        </div>
        <div className="relative">
          <button
            ref={bellRef}
            onClick={toggleNotifications}
            aria-label={notes.unread ? `Notifications, ${notes.unread} new` : 'Notifications'}
            aria-expanded={notifOpen}
            aria-controls="notifications-panel"
            className="relative p-2 max-sm:p-2.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container transition-colors"
          >
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">notifications</span>
            {notes.unread > 0 && (
              <span className="absolute top-1.5 right-1.5 h-4 min-w-4 px-0.5 rounded-full bg-primary-container text-on-primary-container text-[10px] flex items-center justify-center font-bold">
                {notes.unread > 9 ? '9+' : notes.unread}
              </span>
            )}
          </button>
          {notifOpen && (
            <div
              ref={panelRef}
              id="notifications-panel"
              role="region"
              aria-label="Notifications"
              className="absolute right-0 top-full mt-2 w-80 max-w-[calc(100vw-2rem)] p-space-md rounded-xl bg-surface-container-low border border-white/10 shadow-2xl text-left flex flex-col gap-2"
            >
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-primary text-[18px]" aria-hidden="true">notifications</span>
                <span className="text-sm text-on-surface font-semibold">Notifications</span>
                {notes.items.length > 0 && (
                  <button type="button" onClick={notes.clear} className="ml-auto text-[11px] text-primary underline">Clear</button>
                )}
              </div>
              {notes.items.length === 0 ? (
                <p className="text-xs text-on-surface-variant leading-relaxed">
                  Nothing yet. CARA adds a notification here when an assessment gives a recommendation that matches your setting.
                </p>
              ) : (
                <ul className="flex flex-col gap-1.5 max-h-80 overflow-y-auto">
                  {notes.items.map((n) => (
                    <li key={n.id} className="rounded-lg bg-surface-container px-2.5 py-2 flex flex-col gap-1">
                      <div className="flex items-center gap-2">
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${BADGE_CLASS[n.priority]}`}>P{n.priority} {n.recommendation}</span>
                        <span className="ml-auto text-[10px] text-on-surface-variant font-mono">{n.at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                      </div>
                      <span className="text-[11px] text-on-surface-variant">Because {n.because}{n.seed ? ` • scenario #${n.seed}` : ''}</span>
                    </li>
                  ))}
                </ul>
              )}
              <Link to="/settings" onClick={() => setNotifOpen(false)} className="text-[11px] text-primary underline self-start">Notification settings</Link>
            </div>
          )}
        </div>
        <ProfileMenu />
      </div>
    </header>
  );
}
