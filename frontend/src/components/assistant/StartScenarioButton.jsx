// Car-style push-start button (like an ENGINE START / STOP button). The first press starts the drive: CARA welcomes the
// driver and assesses a random test scenario. Every later press generates a NEW random scenario.
// Uses the existing palette and glow styles only.
// `compact`: smaller version without the caption (Overview hero).
export default function StartScenarioButton({ started, busy, disabled, onPress, compact = false }) {
  const label = busy ? 'ASSESSING' : started ? 'NEW' : 'START';
  const sub = busy ? 'please wait' : started ? 'random scenario' : 'drive + scenario';
  return (
    <div className={`flex flex-col items-center ${compact ? 'gap-1.5' : 'gap-3'}`}>
      {/* chrome bezel */}
      <div className="p-[6px] rounded-full bg-gradient-to-b from-surface-bright via-surface-container-highest to-surface-container-lowest shadow-[0_10px_30px_rgba(0,0,0,0.55)]">
        <button
          type="button"
          onClick={onPress}
          disabled={disabled || busy}
          aria-label={started ? 'Generate a new random scenario' : 'Start the drive and assess a random scenario'}
          className={`group relative ${compact ? 'w-28 h-28' : 'w-36 h-36'} rounded-full flex flex-col items-center justify-center gap-0.5 border-2 transition-all
            bg-[radial-gradient(circle_at_50%_35%,rgba(255,255,255,0.08),transparent_60%)] bg-surface-container-lowest
            ${busy ? 'border-primary animate-pulse' : 'border-primary-container/70 hover:border-primary-container'}
            shadow-[inset_0_4px_14px_rgba(0,0,0,0.7),0_0_28px_rgba(0,212,255,0.28)] hover:shadow-[inset_0_4px_14px_rgba(0,0,0,0.7),0_0_40px_rgba(0,212,255,0.45)]
            active:scale-[0.97] disabled:opacity-50 disabled:cursor-not-allowed`}
        >
          <span
            className={`material-symbols-outlined ${compact ? 'text-[28px]' : 'text-[34px]'} ${busy ? 'text-primary' : 'text-primary-container'} drop-shadow-[0_0_8px_rgba(0,212,255,0.7)]`}
            aria-hidden="true"
          >
            {busy ? 'progress_activity' : started ? 'shuffle' : 'power_settings_new'}
          </span>
          <span className="text-on-surface font-bold tracking-[0.2em] text-sm">{label}</span>
          <span className="text-[9px] uppercase tracking-[0.18em] text-on-surface-variant">{sub}</span>
          {/* status LED */}
          <span
            aria-hidden="true"
            className={`absolute bottom-3 h-1.5 w-6 rounded-full ${started ? 'bg-tertiary shadow-[0_0_8px_rgba(106,247,186,0.8)]' : 'bg-surface-container-highest'}`}
          ></span>
        </button>
      </div>
      <span className="text-[10px] uppercase tracking-widest text-on-surface-variant">{compact ? 'Talk to CARA' : 'Random scenario • demo'}</span>
    </div>
  );
}
