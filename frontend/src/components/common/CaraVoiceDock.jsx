import { Link } from 'react-router-dom';
import { useCaraVoice } from '../../context/CaraVoiceContext';

// Small round voice indicator in the corner of every screen while CARA's voice session runs. No conversation text:
// the driver just listens. Buttons: talk now, stop CARA, open the text transcript.
export default function CaraVoiceDock() {
  const v = useCaraVoice();
  if (!v.active) return null;
  const { speech } = v;
  const state = speech.speaking ? 'speaking' : speech.listening ? 'listening' : v.busy ? 'thinking' : v.paused ? 'paused' : 'idle';
  const ICON = { speaking: 'graphic_eq', listening: 'mic', thinking: 'progress_activity', paused: 'mic_off', idle: 'mic' };
  const WORD = { speaking: 'CARA speaking', listening: 'Listening', thinking: 'Thinking', paused: 'Tap mic to talk', idle: 'CARA on' };
  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed z-50 bottom-5 right-5 flex items-center gap-2 pl-2 pr-3 py-2 rounded-full bg-surface-container-lowest/90 backdrop-blur-xl border border-primary-container/40 shadow-[0_8px_30px_rgba(0,0,0,0.55),0_0_24px_rgba(0,212,255,0.25)]"
    >
      <button
        type="button"
        onClick={v.talk}
        disabled={!speech.canListen || speech.listening}
        aria-label="Talk to CARA now"
        title={speech.canListen ? 'Talk to CARA now' : 'Speech recognition is not available in this browser'}
        className={`w-11 h-11 rounded-full flex items-center justify-center transition-all ${
          state === 'listening'
            ? 'bg-error text-on-error animate-pulse'
            : state === 'speaking'
              ? 'bg-primary-container text-on-primary-container shadow-[0_0_18px_rgba(0,212,255,0.6)]'
              : 'bg-surface-container-high text-primary'
        }`}
      >
        <span className={`material-symbols-outlined text-[22px] ${state === 'thinking' ? 'animate-spin' : ''}`} aria-hidden="true">
          {ICON[state]}
        </span>
      </button>
      <span className="text-xs font-semibold text-on-surface whitespace-nowrap">{WORD[state]}</span>
      <Link to="/assistant" aria-label="Show the conversation as text" title="Show the conversation as text" className="w-8 h-8 rounded-full flex items-center justify-center text-on-surface-variant hover:text-primary hover:bg-surface-container">
        <span className="material-symbols-outlined text-[18px]" aria-hidden="true">chat</span>
      </Link>
      <button
        type="button"
        onClick={v.stop}
        aria-label="Stop CARA"
        title="Stop CARA"
        className="w-8 h-8 rounded-full flex items-center justify-center text-on-surface-variant hover:text-error hover:bg-surface-container"
      >
        <span className="material-symbols-outlined text-[18px]" aria-hidden="true">power_settings_new</span>
      </button>
    </div>
  );
}
