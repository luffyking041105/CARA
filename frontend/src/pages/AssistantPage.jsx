import { useCallback, useEffect, useRef, useState } from 'react';
import { getDemoRandom, postChat } from '../api/caraApi';
import { useApiStatus } from '../context/ApiStatusContext';
import useSpeech from '../hooks/useSpeech';
import { useLiveTwin } from '../context/LiveTwinContext';
import StatusTag from '../components/common/StatusTag';
import StartScenarioButton from '../components/assistant/StartScenarioButton';
import ScenarioPanel from '../components/assistant/ScenarioPanel';

// CARA's voice-to-voice conversation screen.
// Flow: START -> welcome -> "let me assess the situation" -> random scenario through the real models and Table II ->
// spoken briefing -> open, friendly conversation (hands-free: CARA listens again after each reply).
// The safety advice always comes from the deterministic rules; the LLM only talks about it (backend/app/conversation.py).

const WELCOME = "Hey there, welcome aboard! I'm CARA, your driving buddy. Let me assess the situation.";
const NEXT = 'Alright, a brand new scenario. Let me assess the situation.';
const CHECKED = "Okay, I've checked the car, you and the road.";

const SOURCE_NOTE = {
  llm: (m) => `Words by ${m.model}, checked. Advice from the fixed rules.`,
  template: () => 'Fixed wording (the LLM was unavailable or its reply failed the checks).',
  safety_template: () => 'Fixed safety message (keyword rule, not the LLM).',
  rule: () => 'Fixed reply: self-reported mood detected by a keyword rule.',
  script: () => 'Scripted line.',
};

export default function AssistantPage() {
  const api = useApiStatus();
  const online = api.status === 'online';
  const speech = useSpeech();
  const twin = useLiveTwin();
  const [voiceOn, setVoiceOn] = useState(true);
  const [handsFree, setHandsFree] = useState(true);
  const [messages, setMessages] = useState([]); // {role: 'assistant'|'user', content, source?, model?}
  const [snapshot, setSnapshot] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [draft, setDraft] = useState('');
  const started = messages.length > 0;

  // Refs so async flows always see the latest values.
  const live = useRef({});
  live.current = { messages, snapshot, voiceOn, handsFree, speech };
  const endRef = useRef(null);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [messages, speech.interim]);

  const add = (msg) => {
    live.current.messages = [...live.current.messages, msg];
    setMessages(live.current.messages);
  };

  const say = async (content, meta = { source: 'script' }) => {
    add({ role: 'assistant', content, ...meta });
    await live.current.speech.speak(content, live.current.voiceOn);
  };

  const assess = async ({ seed, reportedMood } = {}) => {
    const snap = await getDemoRandom({ seed, reportedMood });
    live.current.snapshot = snap;
    setSnapshot(snap);
    twin.setSnapshot(snap); // the twin screens now show the scenario CARA is talking about
    await say(CHECKED);
    const b = await postChat({ mode: 'briefing', facts: snap.explanation_facts });
    await say(b.reply, { source: b.source, model: b.model });
  };

  // Hands-free: after CARA speaks, listen for the driver's answer.
  const listenAndSend = useCallback(async () => {
    setError(null);
    try {
      const text = await live.current.speech.listen();
      if (text) await send(text); // eslint-disable-line no-use-before-define
    } catch (e) {
      setError(e.message);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const afterTurn = () => {
    const { handsFree: hf, voiceOn: v, speech: s } = live.current;
    // short pause so the microphone does not pick up the end of CARA's own voice
    if (hf && v && s.canListen) setTimeout(listenAndSend, 350);
  };

  // "Test voice": checks speaker, voices and microphone, and reports in plain words.
  const [check, setCheck] = useState(null);
  const testVoice = async () => {
    setError(null);
    setCheck({ running: true, lines: [] });
    const lines = await live.current.speech.diagnose();
    setCheck({ running: true, lines, step: 'speaking' });
    await live.current.speech.speak('Hi, this is CARA. Can you hear me? After this, say something.', true);
    setCheck({ running: true, lines, step: 'listening' });
    let heard = null;
    let micError = null;
    try {
      heard = await live.current.speech.listen();
    } catch (e) {
      micError = e.message;
    }
    const micLine = micError
      ? { ok: false, text: micError }
      : heard
        ? { ok: true, text: `Microphone works. I heard: “${heard}”` }
        : { ok: false, text: "The microphone opened but heard nothing. Check the input device in Windows sound settings and speak after the test sentence." };
    setCheck({ running: false, lines: [...lines, { ok: null, text: 'Did you hear the test sentence? If not: check the volume and output device, or pick a different voice below.' }, micLine] });
  };

  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const pressStart = () =>
    run(async () => {
      live.current.speech.stopListening();
      live.current.speech.stopSpeaking();
      await say(started ? NEXT : WELCOME);
      await assess();
    }).then(afterTurn);

  async function send(text) {
    const content = text.trim();
    if (!content) return;
    setDraft('');
    add({ role: 'user', content });
    await run(async () => {
      const facts = live.current.snapshot?.explanation_facts ?? null;
      const history = live.current.messages.filter((m) => m.source !== 'script' || m.role === 'user');
      const r = await postChat({ messages: history, facts });
      await say(r.reply, { source: r.source, model: r.model });
      if (r.action === 'reassess' && live.current.snapshot?.scenario) {
        // Same scenario, with the mood the driver just reported. The rules decide again.
        await assess({ seed: live.current.snapshot.scenario.seed, reportedMood: r.self_report.mood });
      }
    });
    afterTurn();
  }

  return (
    <div className="flex flex-col w-full gap-space-xl max-w-7xl mx-auto pb-12">
      <section className="flex flex-col gap-2 pb-2 border-b border-surface-container-high/60 max-w-3xl">
        <div className="flex flex-wrap items-center gap-2 text-primary text-xs uppercase tracking-widest font-semibold">
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">record_voice_over</span>
          <span>Voice assistant • Llama 3 (local) • checked</span>
          <StatusTag kind={online ? 'backend' : 'not-implemented'}>{online ? null : 'API offline'}</StatusTag>
        </div>
        <h1 className="text-3xl lg:text-4xl text-on-surface font-semibold tracking-tight">CARA Conversation</h1>
        <p className="text-on-surface-variant text-sm">
          Talk to CARA like a buddy. Press START: CARA welcomes you, assesses a random test scenario with the trained models and the
          Table II rules, and talks you through it. Ask anything, or just chat. Tell CARA how you feel (“I’m really tired”) and it
          re-checks with your report. The safety advice always comes from the fixed rules, never from the language model.
        </p>
      </section>

      {!online && (
        <div role="status" className="rounded-2xl border border-error/40 bg-error-container/20 p-space-md text-sm text-on-surface">
          {api.status === 'checking' ? 'Checking the CARA API…' : `The CARA API is not reachable (${api.error}). Start the backend, then `}
          {api.status === 'offline' && (
            <button type="button" className="underline text-primary" onClick={api.recheck}>check again</button>
          )}
        </div>
      )}

      <section className="grid grid-cols-1 xl:grid-cols-12 gap-space-lg items-start">
        {/* Conversation */}
        <div className="xl:col-span-7 rounded-2xl bg-surface-container-low border border-surface-container-high/80 flex flex-col min-h-[520px]">
          <div className="flex-1 overflow-y-auto max-h-[60vh] p-space-md flex flex-col gap-3" aria-live="polite" aria-label="Conversation">
            {!started && (
              <p className="m-auto text-sm text-on-surface-variant text-center max-w-sm">
                Press <strong className="text-on-surface">START</strong> to begin. Your browser only allows CARA to speak after you click
                something on the page.
              </p>
            )}
            {messages.map((m, i) => (
              <div key={i} className={`flex flex-col max-w-[85%] ${m.role === 'user' ? 'self-end items-end' : 'self-start items-start'}`}>
                <div
                  className={`rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                    m.role === 'user'
                      ? 'bg-primary-container text-on-primary-container rounded-br-md'
                      : 'bg-surface-container text-on-surface border border-surface-container-high rounded-bl-md'
                  }`}
                >
                  {m.content}
                </div>
                {m.role === 'assistant' && m.source && m.source !== 'script' && (
                  <span className="mt-1 text-[10px] text-on-surface-variant">{SOURCE_NOTE[m.source]?.(m)}</span>
                )}
              </div>
            ))}
            {speech.listening && (
              <div className="self-end max-w-[85%] rounded-2xl px-4 py-2.5 text-sm italic text-on-surface-variant border border-dashed border-primary/50">
                {speech.interim || 'Listening…'}
              </div>
            )}
            {busy && <span className="self-start text-xs text-on-surface-variant">CARA is thinking…</span>}
            <div ref={endRef} />
          </div>

          {error && (
            <p role="alert" className="mx-space-md mb-2 text-xs text-error">
              {error}
            </p>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              live.current.speech.stopListening();
              send(draft);
            }}
            className="border-t border-surface-container-high/60 p-space-sm flex items-center gap-2"
          >
            <button
              type="button"
              onClick={() => (speech.listening ? speech.stopListening() : listenAndSend())}
              disabled={!online || busy || !speech.canListen}
              aria-pressed={speech.listening}
              aria-label={speech.listening ? 'Stop listening' : 'Talk to CARA'}
              title={speech.canListen ? 'Talk to CARA' : 'Speech recognition is not available in this browser'}
              className={`shrink-0 w-11 h-11 rounded-full flex items-center justify-center transition-all disabled:opacity-40 ${
                speech.listening
                  ? 'bg-error text-on-error shadow-[0_0_16px_rgba(255,100,100,0.5)] animate-pulse'
                  : 'bg-primary-container text-on-primary-container shadow-[0_0_16px_rgba(0,212,255,0.35)]'
              }`}
            >
              <span className="material-symbols-outlined text-[22px]" aria-hidden="true">{speech.listening ? 'stop' : 'mic'}</span>
            </button>
            <label htmlFor="cara-message" className="sr-only">Message to CARA</label>
            <input
              id="cara-message"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder={speech.canListen ? 'Tap the mic and talk, or type here…' : 'Type a message…'}
              disabled={!online}
              maxLength={1000}
              className="flex-1 min-w-0 rounded-xl bg-surface-container border border-surface-container-highest px-3 py-2.5 text-sm text-on-surface focus:outline focus:outline-2 focus:outline-primary"
            />
            <button
              type="submit"
              disabled={!online || busy || !draft.trim()}
              className="shrink-0 px-4 py-2.5 rounded-xl bg-surface-container-high text-on-surface text-xs font-semibold disabled:opacity-40 hover:bg-surface-bright"
            >
              Send
            </button>
          </form>
        </div>

        {/* Controls + scenario */}
        <div className="xl:col-span-5 flex flex-col gap-space-lg">
          <div className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-lg flex flex-col sm:flex-row items-center gap-space-lg">
            <StartScenarioButton started={started} busy={busy} disabled={!online} onPress={pressStart} />
            <div className="flex flex-col gap-2 text-xs text-on-surface-variant w-full min-w-0">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={voiceOn} onChange={(e) => { setVoiceOn(e.target.checked); if (!e.target.checked) speech.stopSpeaking(); }} />
                CARA speaks out loud
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={handsFree} onChange={(e) => setHandsFree(e.target.checked)} disabled={!speech.canListen} />
                Hands-free (listen after each reply)
              </label>
              {speech.voices.length > 0 && (
                <label className="flex flex-col gap-1">
                  Voice
                  <select
                    value={speech.voiceName}
                    onChange={(e) => speech.setVoiceName(e.target.value)}
                    className="w-full min-w-0 truncate rounded-lg bg-surface-container border border-surface-container-highest px-2 py-1.5 text-on-surface"
                  >
                    {speech.voices.map((v) => (
                      <option key={v.name} value={v.name}>
                        {v.name} {v.localService ? '(local)' : '(online)'}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <button
                type="button"
                onClick={testVoice}
                disabled={busy || check?.running || speech.listening}
                className="w-fit px-3 py-1.5 rounded-lg bg-surface-container-high text-on-surface font-semibold flex items-center gap-1.5 hover:bg-surface-bright disabled:opacity-50"
              >
                <span className="material-symbols-outlined text-[16px]" aria-hidden="true">graphic_eq</span>
                {check?.running ? (check.step === 'listening' ? 'Say something now…' : 'Testing…') : 'Test voice'}
              </button>
              {speech.speaking && (
                <button type="button" onClick={speech.stopSpeaking} className="w-fit px-3 py-1.5 rounded-lg bg-surface-container-highest text-on-surface font-semibold">
                  Stop speaking
                </button>
              )}
              <p className="text-[10px] leading-relaxed">
                Voice uses the browser’s built-in speech features. In Chrome and Edge, speech recognition (and “Online / Natural”
                voices) are processed by Google’s or Microsoft’s cloud service. {!speech.canListen && 'This browser has no speech recognition: type instead.'}
              </p>
            </div>
          </div>
          {(check?.lines?.length > 0 || speech.lastIssue) && (
            <section aria-live="polite" className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-md flex flex-col gap-1.5 text-xs">
              <span className="text-sm text-on-surface font-semibold">Voice check</span>
              {check?.lines?.map((l) => (
                <span key={l.text} className="flex items-start gap-2">
                  <span
                    className={`material-symbols-outlined text-[16px] shrink-0 ${l.ok === true ? 'text-tertiary' : l.ok === false ? 'text-error' : 'text-primary'}`}
                    aria-hidden="true"
                  >
                    {l.ok === true ? 'check_circle' : l.ok === false ? 'error' : 'help'}
                  </span>
                  <span className="text-on-surface-variant">{l.text}</span>
                </span>
              ))}
              {speech.lastIssue && !check?.running && (
                <span className="flex items-start gap-2 text-secondary">
                  <span className="material-symbols-outlined text-[16px] shrink-0" aria-hidden="true">info</span>
                  {speech.lastIssue}
                </span>
              )}
            </section>
          )}
          <ScenarioPanel snapshot={snapshot} />
        </div>
      </section>
    </div>
  );
}
