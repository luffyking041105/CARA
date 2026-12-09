import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { postChat } from '../api/caraApi';
import useSpeech from '../hooks/useSpeech';
import { useLiveTwin } from './LiveTwinContext';
import { useAuth } from './AuthContext';

// CARA's voice guide: ONE conversation that runs in the background on every screen.
//   START CARA (top bar, or the Conversation page) -> welcome -> "let me assess the situation" -> a new random scenario,
//   which every screen shows -> spoken briefing -> CARA opens the screen behind the advice and highlights the part
//   (nothing is highlighted when the rules found no problem) -> hands-free: the driver just talks.
//   "How is the engine?" -> the Vehicle Twin opens with the engine highlighted, and CARA answers about it.
// The driver only HEARS CARA; the text transcript is on the Conversation page for anyone who wants to read it.
//
// Single source of truth: CARA always talks about the scenario in LiveTwinContext, i.e. exactly what the screens show.
// If that scenario changes outside the conversation (New random scenario, a mood button), CARA re-briefs on it.
// Which screen and part to show is decided by fixed backend rules (backend/app/focus.py), never by the LLM.

const SCREEN_PATH = { overview: '/', vehicle: '/vehicle-twin', driver: '/driver-twin', environment: '/env-twin' };
// The welcome greets the driver by first name when their profile has one; later lines only use it when it fits
// (the backend decides that for CARA's chat replies).
export const welcomeLine = (name) =>
  `Hey ${name || 'there'}, welcome aboard! I'm CARA, your co-pilot and driving buddy for this trip. Let me assess the situation.`;
const TITLES = new Set(['mr', 'mrs', 'ms', 'miss', 'mx', 'dr', 'prof', 'sir', 'madam']);
// Same rule as the backend (conversation.first_name): first word, titles skipped, letters of any script only.
export function firstName(displayName) {
  let words = String(displayName ?? '').split(/\s+/).map((w) => w.replace(/^[.,;:!?"()[\]{}]+|[.,;:!?"()[\]{}]+$/g, '')).filter(Boolean);
  if (words.length > 1 && TITLES.has(words[0].toLowerCase())) words = words.slice(1);
  const w = words[0] ?? '';
  if (w.length > 30 || !/^\p{L}(?:[\p{L}\p{M}]|['-](?=\p{L}))*$/u.test(w)) return null;
  return w[0].toUpperCase() + w.slice(1);
}
// Friendly check-ins when the driver has been quiet for a while (company for lonely drivers). Fixed lines, no LLM.
const CHECK_INS = [
  "Still with me? I'm right here if you feel like chatting.",
  "It's gone a bit quiet. Want to hear a joke or a fun fact?",
  "How's the drive going so far?",
  'Tell me something good that happened today.',
  "I'm here keeping you company. What kind of music are you into?",
];
const CHECK_IN_AFTER = 3; // silent listens (about 20 to 30 seconds in Chrome) before a check-in
const NEXT = 'Alright, a brand new scenario. Let me assess the situation.';
const CHECKED = "Okay, I've checked the car, you and the road.";
const CHANGED_SCENARIO = 'I see the scenario has changed. Let me take a look.';
const CHANGED_MOOD = (mood) => `Got it, you're feeling ${mood.toLowerCase()}. Let me re-check with that.`;
const MAX_SILENT_LISTENS = 8; // after this many silent listens in a row CARA stops listening until the mic is tapped
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// Symbols a speech voice reads badly ("ERS 90.2 ≥ 85") -> words. Only the spoken audio changes, not the transcript.
export const spoken = (text) =>
  text
    .replace(/\s*≥\s*/g, ' at or above ')
    .replace(/\s*≤\s*/g, ' at or below ')
    .replace(/\s+<\s+/g, ' below ')
    .replace(/\s+>\s+/g, ' above ')
    .replace(/\bERS\b/g, 'road risk score')
    .replace(/\bVHS\b/g, 'vehicle health score');

const CaraVoiceContext = createContext(null);

export function CaraVoiceProvider({ children }) {
  const speech = useSpeech();
  const twin = useLiveTwin();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [active, setActive] = useState(false); // a voice session is running
  const [messages, setMessages] = useState([]); // transcript {role, content, source?, model?}
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [voiceOn, setVoiceOn] = useState(true);
  const [handsFree, setHandsFree] = useState(true);
  const [guide, setGuide] = useState(true); // open the screen and highlight the part CARA talks about
  const [focus, setFocus] = useState(null); // {screen, target, label, problem, at}
  const [paused, setPaused] = useState(false); // stopped listening after silence; the mic button resumes

  // The driver's saved voice settings (Settings page) apply whenever they load or change.
  const { settings, profile } = useAuth();
  const nameRef = useRef(null);
  nameRef.current = firstName(profile?.display_name);
  const { voice_replies: savedVoiceOn, voice_name: savedVoice, voice_rate: savedRate, voice_pitch: savedPitch } = settings;
  useEffect(() => setVoiceOn(savedVoiceOn), [savedVoiceOn]);
  useEffect(() => speech.setTuning({ rate: savedRate, pitch: savedPitch }), [speech.setTuning, savedRate, savedPitch]);
  // (depends on the NUMBER of voices, not the list, so a voice picked for this session is not overridden on re-render)
  const { setVoiceName, voices } = speech;
  const voiceCount = voices.length;
  const voicesRef = useRef(voices);
  voicesRef.current = voices;
  useEffect(() => {
    if (savedVoice && voicesRef.current.some((v) => v.name === savedVoice)) setVoiceName(savedVoice);
  }, [savedVoice, voiceCount, setVoiceName]);

  // Refs so async flows always see the latest values.
  const r = useRef({});
  r.current = { messages, voiceOn, handsFree, guide, speech, active, pathname, snapshot: twin.snapshot };
  const briefed = useRef(null); // the snapshot CARA last briefed the driver on
  const agentLoading = useRef(false); // CARA itself is loading a scenario (not an outside change)
  const token = useRef(0); // bumped to cancel the listening loop
  const queue = useRef(Promise.resolve()); // turns run one after another, never at the same time

  const add = (msg) => {
    r.current.messages = [...r.current.messages, msg];
    setMessages(r.current.messages);
  };

  const say = async (content, meta = { source: 'script' }) => {
    add({ role: 'assistant', content, ...meta });
    await r.current.speech.speak(spoken(content), r.current.voiceOn);
  };

  // Show what CARA is talking about. On the Conversation page CARA stays there (the text view).
  const show = (f) => {
    if (!f) {
      setFocus(null);
      return;
    }
    if (r.current.guide && r.current.pathname !== '/assistant' && SCREEN_PATH[f.screen] && r.current.pathname !== SCREEN_PATH[f.screen]) {
      navigate(SCREEN_PATH[f.screen]);
    }
    setFocus({ ...f, at: Date.now() });
  };

  const run = (fn) => {
    const p = queue.current.then(async () => {
      setBusy(true);
      setError(null);
      try {
        await fn();
      } catch (e) {
        setError(e.message);
      } finally {
        setBusy(false);
      }
    });
    queue.current = p;
    return p;
  };

  const brief = async (snap) => {
    briefed.current = snap;
    const b = await postChat({ mode: 'briefing', facts: snap.explanation_facts });
    show(b.focus); // highlight while CARA explains; nothing when the rules found no problem
    await say(b.reply, { source: b.source, model: b.model });
  };

  const assess = async (opts) => {
    agentLoading.current = true;
    let snap;
    try {
      snap = await twin.assess(opts);
      briefed.current = snap;
    } finally {
      agentLoading.current = false;
    }
    await say(CHECKED);
    await brief(snap);
  };

  // One driver message -> CARA's reply (+ screen focus; + re-assessment when the driver reported a different mood).
  const respond = async (text) => {
    add({ role: 'user', content: text });
    const snap = r.current.snapshot;
    const history = r.current.messages.filter((m) => m.source !== 'script' || m.role === 'user');
    const reply = await postChat({ messages: history, facts: snap?.explanation_facts ?? null });
    show(reply.focus);
    await say(reply.reply, { source: reply.source, model: reply.model });
    if (reply.action === 'reassess' && snap?.scenario) {
      // Same scenario, with the mood the driver just reported. The rules decide again.
      await assess({ seed: snap.scenario.seed, reportedMood: reply.self_report.mood });
    }
  };

  // Hands-free: keep listening between turns while the session runs.
  const checkIns = useRef(0);
  const checkIn = async () => {
    let line = CHECK_INS[checkIns.current % CHECK_INS.length];
    checkIns.current += 1;
    const f = r.current.snapshot?.explanation_facts;
    if (f && f.priority <= 2) line += ` And remember, my advice is still "${f.recommendation}".`;
    await say(line);
  };

  const loop = async (t) => {
    let silent = 0;
    let checkedIn = false;
    setPaused(false);
    while (t === token.current && r.current.active) {
      const { handsFree: hf, voiceOn: v, speech: s } = r.current;
      if (!hf || !v || !s.canListen) return;
      await sleep(350); // so the microphone does not pick up the end of CARA's own voice
      if (t !== token.current) return;
      let text;
      try {
        text = await s.listen();
      } catch (e) {
        setError(e.message);
        setPaused(true);
        return;
      }
      if (t !== token.current) return;
      if (!text) {
        silent += 1;
        if (silent >= MAX_SILENT_LISTENS) {
          setPaused(true);
          return;
        }
        if (silent === CHECK_IN_AFTER && !checkedIn) {
          checkedIn = true; // one check-in per quiet stretch, so CARA never nags
          await run(checkIn);
        }
        continue;
      }
      silent = 0;
      checkedIn = false;
      await run(() => respond(text));
    }
  };

  const startLoop = () => {
    const t = ++token.current;
    loop(t);
  };

  const interrupt = () => {
    token.current += 1;
    r.current.speech.stopListening();
  };

  // START: welcome (first time) and a NEW random scenario that every screen shows.
  const start = useCallback(() => {
    const first = !r.current.active && r.current.messages.length === 0;
    interrupt();
    r.current.speech.stopSpeaking();
    r.current.active = true;
    setActive(true);
    setFocus(null);
    return run(async () => {
      await say(first ? welcomeLine(nameRef.current) : NEXT);
      await assess();
    }).then(startLoop);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const stop = useCallback(() => {
    interrupt();
    r.current.speech.stopSpeaking();
    r.current.active = false;
    setActive(false);
    setPaused(false);
    setFocus(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Typed message (Conversation page) or one push-to-talk turn.
  const send = useCallback((text) => {
    const content = text.trim();
    if (!content) return Promise.resolve();
    interrupt();
    if (!r.current.active) {
      r.current.active = true;
      setActive(true);
    }
    return run(() => respond(content)).then(startLoop);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const talk = useCallback(() => {
    // mic button: listen now (also resumes after silence)
    interrupt();
    if (!r.current.active) {
      r.current.active = true;
      setActive(true);
    }
    const t = ++token.current;
    setPaused(false);
    (async () => {
      try {
        const text = await r.current.speech.listen();
        if (t !== token.current) return;
        if (text) await run(() => respond(text));
        startLoop();
      } catch (e) {
        setError(e.message);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The scenario changed outside the conversation (New random scenario, a mood button): CARA re-briefs on it, so it
  // never talks about a scenario the screens no longer show.
  useEffect(() => {
    const snap = twin.snapshot;
    if (!r.current.active || !snap || agentLoading.current || snap === briefed.current) return;
    const before = briefed.current;
    const sameSeed = before?.scenario?.seed != null && before.scenario.seed === snap.scenario?.seed;
    const line = sameSeed && before.driver?.reported_mood !== snap.driver?.reported_mood
      ? CHANGED_MOOD(snap.driver.reported_mood)
      : CHANGED_SCENARIO;
    briefed.current = snap;
    interrupt();
    r.current.speech.stopSpeaking();
    run(async () => {
      await say(line);
      await brief(snap);
    }).then(startLoop);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [twin.snapshot]);

  const value = useMemo(
    () => ({
      speech, active, messages, busy, error, voiceOn, setVoiceOn, handsFree, setHandsFree, guide, setGuide, focus,
      paused, start, stop, send, talk, interrupt,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [speech, active, messages, busy, error, voiceOn, handsFree, guide, focus, paused, start, stop, send, talk],
  );
  return <CaraVoiceContext.Provider value={value}>{children}</CaraVoiceContext.Provider>;
}

export function useCaraVoice() {
  const ctx = useContext(CaraVoiceContext);
  if (!ctx) throw new Error('useCaraVoice must be used inside <CaraVoiceProvider>');
  return ctx;
}
