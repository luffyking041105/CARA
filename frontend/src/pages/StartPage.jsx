import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { firstName, useCaraVoice } from '../context/CaraVoiceContext';
import DriverAvatar from '../components/common/DriverAvatar';
import caraLogo from '../assets/cara-logo.svg';

// The first screen after sign-in (and every time the app opens, until the driver signs out): the driver's photo and
// name, and one big DRIVE button. DRIVE opens the cockpit and starts CARA (welcome -> assessment -> conversation).
export default function StartPage() {
  const { displayName, vehicleName, profile, logout } = useAuth();
  const voice = useCaraVoice();
  const navigate = useNavigate();
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 30000);
    return () => clearInterval(id);
  }, []);

  const name = firstName(profile?.display_name) ?? displayName;
  const hour = now.getHours();
  const greeting = hour < 5 ? 'Good night' : hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';

  const drive = () => {
    navigate('/overview');
    if (!voice.active) voice.start(); // the click also lets the browser speak and use the microphone
  };

  const signOut = async () => {
    voice.stop();
    await logout();
    navigate('/login', { replace: true });
  };

  const link = 'flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high';

  return (
    <div className="min-h-screen bg-surface flex flex-col items-center justify-center px-6 py-10 relative overflow-hidden">
      <div className="absolute -top-40 left-1/2 -translate-x-1/2 w-[700px] h-[420px] bg-primary-container/10 rounded-full blur-[140px] pointer-events-none" />
      <div className="absolute top-6 left-6 flex items-center gap-2">
        <img src={caraLogo} alt="" className="h-8 w-auto" />
        <span className="font-bold text-lg uppercase tracking-wider text-on-surface">CARA</span>
      </div>
      <div className="absolute top-7 right-6 text-xs text-on-surface-variant font-mono">
        {now.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })} •{' '}
        {now.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}
      </div>

      <main className="relative z-10 flex flex-col items-center gap-6 text-center">
        <Link to="/profile" aria-label="Open your profile" className="rounded-full ring-4 ring-primary-container/30 hover:ring-primary-container/60 transition">
          <DriverAvatar className="w-36 h-36" />
        </Link>
        <div className="flex flex-col gap-1">
          <span className="text-sm text-on-surface-variant">{greeting},</span>
          <h1 className="text-3xl sm:text-4xl font-bold text-on-surface">{name}</h1>
          <span className="text-sm text-on-surface-variant flex items-center justify-center gap-1.5">
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">directions_car</span>
            {vehicleName}
          </span>
        </div>

        <button
          type="button"
          onClick={drive}
          className="mt-4 w-44 h-44 rounded-full bg-primary-container text-on-primary-container flex flex-col items-center justify-center gap-1 font-bold tracking-[0.25em] text-xl shadow-[0_0_40px_rgba(0,212,255,0.45),inset_0_-6px_16px_rgba(0,0,0,0.25)] border-4 border-primary-container/40 hover:brightness-110 active:scale-95 transition focus:outline-none focus-visible:ring-4 focus-visible:ring-primary/60"
        >
          <span className="material-symbols-outlined text-[44px]" aria-hidden="true">power_settings_new</span>
          {voice.active ? 'RESUME' : 'DRIVE'}
        </button>
        <p className="text-xs text-on-surface-variant max-w-sm leading-relaxed">
          Press Drive and CARA checks the car, you and the road, then keeps you company. Talk to CARA any time: “open
          settings”, “play some music”, “search YouTube for…”. While music plays, start with “CARA, …”.
        </p>

        <nav aria-label="Start page" className="flex flex-wrap justify-center gap-1 mt-2">
          <Link to="/apps" className={link}><span className="material-symbols-outlined text-[18px]" aria-hidden="true">apps</span>Apps</Link>
          <Link to="/profile" className={link}><span className="material-symbols-outlined text-[18px]" aria-hidden="true">account_circle</span>Profile</Link>
          <Link to="/settings" className={link}><span className="material-symbols-outlined text-[18px]" aria-hidden="true">settings</span>Settings</Link>
          <button type="button" onClick={signOut} className={link}><span className="material-symbols-outlined text-[18px]" aria-hidden="true">logout</span>Sign out</button>
        </nav>
      </main>
      <p className="absolute bottom-4 text-[11px] text-on-surface-variant/80 px-4 text-center">
        Research prototype. CARA is advisory and does not diagnose. Keep your eyes on the road.
      </p>
    </div>
  );
}
