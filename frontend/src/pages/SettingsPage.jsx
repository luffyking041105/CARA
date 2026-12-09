import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { COMMAND_HELP } from '../utils/voiceCommands';
import { clearAssessments } from '../api/caraApi';
import { DEFAULT_SETTINGS, useAuth } from '../context/AuthContext';
import { useCaraVoice, spoken } from '../context/CaraVoiceContext';
import { useLiveTwin } from '../context/LiveTwinContext';
import { useApiStatus } from '../context/ApiStatusContext';

const card = 'rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-lg flex flex-col gap-space-md';
const btn = 'px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 disabled:opacity-50 disabled:cursor-not-allowed';
const PRIORITY_LABEL = {
  1: 'Only Emergency Alerts (priority 1)',
  2: 'Take Rest or more urgent (1-2)',
  3: 'Slow Down or more urgent (1-3)',
  4: 'Vehicle Service or more urgent (1-4)',
  5: 'Everything, including Safe Driving (1-5)',
};

function Toggle({ label, hint, checked, onChange }) {
  return (
    <label className="flex items-start justify-between gap-space-md cursor-pointer">
      <span className="flex flex-col">
        <span className="text-sm text-on-surface">{label}</span>
        {hint && <span className="text-[11px] text-on-surface-variant">{hint}</span>}
      </span>
      <input type="checkbox" className="mt-1 h-4 w-4 accent-[#00d4ff] shrink-0" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    </label>
  );
}

function Range({ label, value, min, max, step, onChange, format }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="flex justify-between text-sm text-on-surface">
        <span>{label}</span>
        <span className="font-mono text-on-surface-variant">{format(value)}</span>
      </span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="accent-[#00d4ff]" />
    </label>
  );
}

// Settings are saved to the driver's profile on the server, so they follow the driver to any browser.
export default function SettingsPage() {
  const { settings, saveSettings, profile } = useAuth();
  const { speech } = useCaraVoice();
  const twin = useLiveTwin();
  const api = useApiStatus();
  const [draft, setDraft] = useState(settings);
  const [msg, setMsg] = useState(null);
  const [saving, setSaving] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  const [clearMsg, setClearMsg] = useState(null);

  // Load the saved settings once the profile arrives (and again after they are saved).
  const savedKey = JSON.stringify(settings);
  useEffect(() => setDraft(JSON.parse(savedKey)), [savedKey]);

  const set = (k) => (v) => {
    setDraft((d) => ({ ...d, [k]: v }));
    setMsg(null);
  };
  const dirty = JSON.stringify(draft) !== savedKey;

  const save = async () => {
    setSaving(true);
    try {
      await saveSettings(draft);
      setMsg({ ok: true, text: 'Settings saved.' });
    } catch (e) {
      setMsg({ ok: false, text: e.message });
    } finally {
      setSaving(false);
    }
  };

  const testVoice = () => {
    speech.setTuning({ rate: draft.voice_rate, pitch: draft.voice_pitch });
    if (draft.voice_name) speech.setVoiceName(draft.voice_name);
    speech.speak(spoken("Hi, it's CARA. This is how I'll sound on your drive."), true).finally(() => {
      speech.setTuning({ rate: settings.voice_rate, pitch: settings.voice_pitch }); // back to the saved values
    });
  };

  const clearHistory = async () => {
    setClearMsg(null);
    try {
      const r = await clearAssessments();
      setClearMsg({ ok: true, text: `Deleted ${r.deleted} stored assessment${r.deleted === 1 ? '' : 's'}.` });
    } catch (e) {
      setClearMsg({ ok: false, text: e.message });
    } finally {
      setConfirmClear(false);
    }
  };

  const Msg = ({ m }) =>
    m ? (
      <p role={m.ok ? 'status' : 'alert'} className={`text-xs rounded-lg px-3 py-2 ${m.ok ? 'bg-tertiary/10 text-tertiary' : 'bg-error-container/30 border border-error/40 text-on-surface'}`}>
        {m.text}
      </p>
    ) : null;

  return (
    <div className="flex flex-col w-full gap-space-xl max-w-4xl mx-auto pb-12">
      <section className="flex flex-col gap-2 pb-2 border-b border-surface-container-high/60">
        <div className="flex items-center gap-2 text-primary text-xs uppercase tracking-widest font-semibold">
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">settings</span>
          <span>Saved to your profile</span>
        </div>
        <h1 className="text-3xl lg:text-4xl text-on-surface font-semibold tracking-tight">Settings</h1>
        <p className="text-on-surface-variant text-sm">CARA's voice, what is saved to your history, and which recommendations appear as notifications.</p>
      </section>

      {!profile && <p className="text-sm text-on-surface-variant" role="status">Loading your settings…</p>}

      <section className={card} aria-labelledby="voice-h">
        <h2 id="voice-h" className="text-base text-on-surface font-semibold">CARA's voice</h2>
        <Toggle label="CARA speaks her replies" hint="Off: replies appear as text on the Conversation page only." checked={draft.voice_replies} onChange={set('voice_replies')} />
        <label className="flex flex-col gap-1.5">
          <span className="text-sm text-on-surface">Voice</span>
          <select
            value={draft.voice_name ?? ''}
            onChange={(e) => set('voice_name')(e.target.value || null)}
            className="rounded-xl bg-surface-container px-3 py-2 text-sm text-on-surface border border-surface-container-highest"
          >
            <option value="">Automatic (energetic female voice)</option>
            {speech.voices.map((v) => (
              <option key={v.name} value={v.name}>
                {v.name} {v.localService ? '(on this PC)' : '(online)'}
              </option>
            ))}
          </select>
          {!speech.canSpeak && <span className="text-[11px] text-error">This browser cannot speak. Use Chrome or Edge.</span>}
        </label>
        <Range label="Speaking speed" value={draft.voice_rate} min={0.6} max={1.4} step={0.05} onChange={set('voice_rate')} format={(v) => `${v.toFixed(2)}×`} />
        <Range label="Pitch" value={draft.voice_pitch} min={0.6} max={1.6} step={0.02} onChange={set('voice_pitch')} format={(v) => v.toFixed(2)} />
        <div>
          <button type="button" onClick={testVoice} disabled={!speech.canSpeak} className={`${btn} bg-surface-container-high text-on-surface hover:bg-surface-bright`}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">volume_up</span>Try this voice
          </button>
        </div>
      </section>

      <section className={card} aria-labelledby="assess-h">
        <h2 id="assess-h" className="text-base text-on-surface font-semibold">Assessments</h2>
        <Toggle
          label="Save CARA's assessments to my history"
          hint="Scenarios you start (Start CARA, New scenario, a mood report) and Recommendations runs are stored in your account. Journey Insights is built from this history."
          checked={draft.auto_save}
          onChange={set('auto_save')}
        />
        <Toggle
          label="Plain-language explanation by default"
          hint="On the Recommendations screen. Llama 3 only re-words the rule's decision; the text is checked."
          checked={draft.explain_default}
          onChange={set('explain_default')}
        />
        <label className="flex flex-col gap-1.5">
          <span className="text-sm text-on-surface">Twin screens show</span>
          <select
            value={twin.mode}
            onChange={(e) => twin.setMode(e.target.value)}
            className="rounded-xl bg-surface-container px-3 py-2 text-sm text-on-surface border border-surface-container-highest"
          >
            <option value="backend">Backend scenario (trained models + Table II){api.status !== 'online' ? ' — API offline' : ''}</option>
            <option value="simulation">Browser simulation (labelled)</option>
          </select>
          <span className="text-[11px] text-on-surface-variant">For this browser session only.</span>
        </label>
      </section>

      <section className={card} aria-labelledby="notif-h">
        <h2 id="notif-h" className="text-base text-on-surface font-semibold">Notifications</h2>
        <label className="flex flex-col gap-1.5">
          <span className="text-sm text-on-surface">Notify me about</span>
          <select
            value={draft.notify_min_priority}
            onChange={(e) => set('notify_min_priority')(Number(e.target.value))}
            className="rounded-xl bg-surface-container px-3 py-2 text-sm text-on-surface border border-surface-container-highest"
          >
            {[1, 2, 3, 4, 5].map((p) => (
              <option key={p} value={p}>{PRIORITY_LABEL[p]}</option>
            ))}
          </select>
          <span className="text-[11px] text-on-surface-variant">Notifications come from the assessments CARA makes (the bell in the top bar).</span>
        </label>
      </section>

      <div className="flex flex-wrap items-center gap-2 sticky bottom-4 z-10">
        <button type="button" onClick={save} disabled={!dirty || saving || !profile} className={`${btn} bg-primary-container text-on-primary-container hover:brightness-110 shadow-[0_0_14px_rgba(0,212,255,0.35)]`}>
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">save</span>
          {saving ? 'Saving…' : 'Save settings'}
        </button>
        <button type="button" onClick={() => setDraft(settings)} disabled={!dirty || saving} className={`${btn} bg-surface-container-high text-on-surface hover:bg-surface-bright`}>
          Undo changes
        </button>
        <button type="button" onClick={() => setDraft(DEFAULT_SETTINGS)} className={`${btn} bg-surface-container-high text-on-surface hover:bg-surface-bright`}>
          Restore defaults
        </button>
        <Msg m={msg} />
      </div>

      <section className={`${card} border-error/30`} aria-labelledby="data-h">
        <h2 id="data-h" className="text-base text-on-surface font-semibold">My data</h2>
        <p className="text-xs text-on-surface-variant">Delete every assessment stored in your account. Journey Insights will be empty afterwards. This cannot be undone.</p>
        {!confirmClear ? (
          <div>
            <button type="button" onClick={() => setConfirmClear(true)} className={`${btn} bg-error-container/40 text-on-surface hover:bg-error-container/60`}>
              <span className="material-symbols-outlined text-[16px]" aria-hidden="true">delete_forever</span>Clear my history
            </button>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2" role="alertdialog" aria-label="Confirm deleting your history">
            <span className="text-sm text-on-surface">Delete all your stored assessments?</span>
            <button type="button" onClick={clearHistory} className={`${btn} bg-error text-on-error`}>Yes, delete</button>
            <button type="button" onClick={() => setConfirmClear(false)} className={`${btn} bg-surface-container-high text-on-surface`}>Cancel</button>
          </div>
        )}
        <Msg m={clearMsg} />
      </section>

      <VoiceCommandsCard />
    </div>
  );
}

// Everything CARA understands as a command (fixed rules in utils/voiceCommands.js; no LLM involved).
function VoiceCommandsCard() {
  const { hash } = useLocation();
  useEffect(() => {
    if (hash === '#voice-commands') setTimeout(() => document.getElementById('voice-commands')?.scrollIntoView({ behavior: 'smooth' }), 300);
  }, [hash]);
  return (
    <section id="voice-commands" className={card} aria-labelledby="voice-commands-h">
      <h2 id="voice-commands-h" className="text-base text-on-surface font-semibold">Voice commands</h2>
      <p className="text-xs text-on-surface-variant">
        Say these to CARA while driving (or type them on the Conversation page). They work by fixed rules, so they always do
        the same thing. While music or a video plays, start with “CARA, …”. Anything else is a normal chat with CARA.
      </p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-space-md">
        {COMMAND_HELP.map((g) => (
          <div key={g.group} className="flex flex-col gap-1.5">
            <h3 className="text-xs uppercase tracking-wider text-on-surface-variant font-semibold">{g.group}</h3>
            <ul className="flex flex-wrap gap-1.5">
              {g.examples.map((x) => (
                <li key={x} className="px-2.5 py-1 rounded-full bg-surface-container text-xs text-on-surface">“{x}”</li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}
