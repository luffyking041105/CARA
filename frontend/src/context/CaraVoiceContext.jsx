import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { clearAssessments, postChat } from '../api/caraApi';
import useSpeech from '../hooks/useSpeech';
import { useLiveTwin } from './LiveTwinContext';
import { DEFAULT_SETTINGS, useAuth } from './AuthContext';
import { useMedia } from './MediaContext';
import { findCommandInNoise, parseCommands, parseConfirm } from '../utils/voiceCommands';
import { loadYouTubeApi } from '../utils/youtube';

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

const SCREEN_PATH = { overview: '/overview', vehicle: '/vehicle-twin', driver: '/driver-twin', environment: '/env-twin' };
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
  const auth = useAuth();
  const { settings, profile } = auth;
  const media = useMedia();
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
  r.current = { messages, voiceOn, handsFree, guide, speech, active, pathname, snapshot: twin.snapshot, media, auth };
  const pending = useRef(null); // a command waiting for "yes" / "no" (clear my history)
  const briefed = useRef(null); // the snapshot CARA last briefed the driver on
  const agentLoading = useRef(false); // CARA itself is loading a scenario (not an outside change)
  const token = useRef(0); // bumped to cancel the listening loop
  const queue = useRef(Promise.resolve()); // turns run one after another, never at the same time

  const add = (msg) => {
    r.current.messages = [...r.current.messages, msg];
    setMessages(r.current.messages);
  };

  // While CARA speaks, any music or video is turned down, then back up.
  const say = async (content, meta = { source: 'script' }) => {
    add({ role: 'assistant', content, ...meta });
    const m = r.current.media;
    m.duck(true);
    try {
      await r.current.speech.speak(spoken(content), r.current.voiceOn);
    } finally {
      m.duck(false);
    }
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

  // ---------------------------------------------------------------- voice commands (fixed rules, no LLM)
  const done = (line) => say(line, { source: 'command' });

  const saveSetting = async (changes) => {
    await r.current.auth.saveSettings(changes);
    r.current.speech.setTuning({ rate: changes.voice_rate, pitch: changes.voice_pitch });
  };

  const SETTING_RANGE = { voice_pitch: [0.6, 1.6, 'Pitch'], voice_rate: [0.6, 1.4, 'Speed'] };

  const execute = async (c) => {
    const m = r.current.media;
    const st = r.current.auth.settings;
    switch (c.type) {
      case 'navigate': {
        navigate(c.path);
        if (c.part) {
          const h = r.current.snapshot?.vehicle?.health?.[c.part];
          setFocus({ screen: 'vehicle', target: `vehicle.${c.part}`, label: c.label.replace(/^the /, ''), problem: h != null && h < 40, at: Date.now() });
        }
        return done(c.path === '/' ? 'Here is the start page.' : `Opening ${c.label}.`);
      }
      case 'back':
        navigate(-1);
        return done('Going back.');
      case 'scroll': {
        const by = { down: 0.75, up: -0.75 }[c.dir];
        if (by) window.scrollBy({ top: by * window.innerHeight, behavior: 'smooth' });
        else window.scrollTo({ top: c.dir === 'top' ? 0 : document.body.scrollHeight, behavior: 'smooth' });
        return undefined;
      }
      case 'media':
        return executeMedia(c, m);
      case 'setting': {
        if (c.key === 'voice_reset') {
          await saveSetting({ voice_pitch: DEFAULT_SETTINGS.voice_pitch, voice_rate: DEFAULT_SETTINGS.voice_rate });
          return done("I'm back to my normal voice.");
        }
        if (SETTING_RANGE[c.key]) {
          const [lo, hi, name] = SETTING_RANGE[c.key];
          const now = st[c.key];
          const want = Math.round(Math.min(hi, Math.max(lo, c.value ?? now + c.delta)) * 100) / 100;
          if (want === now) return done(`${name} is already at ${c.delta > 0 ? 'the highest' : c.delta < 0 ? 'the lowest' : ''} ${now.toFixed(2)}.`.replace('  ', ' '));
          await saveSetting({ [c.key]: want });
          return done(`${name} is now ${want.toFixed(2)}. How does this sound?`);
        }
        if (c.key === 'voice_replies') {
          if (!c.value) {
            await done("Okay, I'll stop speaking. I'll stop listening too, so turn voice replies back on in Settings when you want me back.");
            await r.current.auth.saveSettings({ voice_replies: false });
            return undefined;
          }
          await r.current.auth.saveSettings({ voice_replies: true });
          return done("I'm back! You'll hear me again.");
        }
        await r.current.auth.saveSettings({ [c.key]: c.value });
        const line = {
          auto_save: c.value ? 'Auto save is on. New assessments will be saved to your history.' : "Auto save is off. New assessments won't be saved.",
          explain_default: c.value ? 'Written explanations are now on by default.' : 'Written explanations are now off by default.',
          notify_min_priority: c.value === 1 ? "I'll only notify you about Emergency Alerts." : c.value === 5 ? "I'll notify you about everything." : `Notification level set to ${c.value}.`,
        }[c.key];
        return done(line ?? 'Done.');
      }
      case 'voice': {
        const sp = r.current.speech;
        if (c.action === 'silence') {
          sp.stopSpeaking();
          return undefined;
        }
        const list = sp.voices;
        if (list.length < 2) return done("This computer only has one English voice, so I can't change it.");
        const i = list.findIndex((v) => v.name === sp.voiceName);
        const nextVoice = list[(i + 1) % list.length];
        sp.setVoiceName(nextVoice.name);
        await r.current.auth.saveSettings({ voice_name: nextVoice.name });
        await sleep(80); // let the new voice take effect
        return done('How about this voice? Say "change your voice" again for another one.');
      }
      case 'scenario':
        await say(NEXT);
        return assess();
      case 'signout':
        await done('Signing you out. Drive safe!');
        stop();
        await r.current.auth.logout();
        navigate('/login', { replace: true });
        return undefined;
      case 'endDrive':
        await done('Okay, ending the drive. See you next time!');
        stop();
        navigate('/');
        return undefined;
      case 'profile': {
        const value = c.value.trim().replace(/(^|\s)(\p{L})/gu, (_, sp, ch) => sp + ch.toUpperCase()).slice(0, 60);
        await r.current.auth.updateProfile({ [c.field]: value });
        if (c.field === 'display_name') nameRef.current = firstName(value);
        return done(c.field === 'display_name' ? `Okay, I'll call you ${firstName(value) ?? value}.` : `Your car is now called ${value}.`);
      }
      case 'clearHistory':
        pending.current = { type: 'clearHistory' };
        return done('Do you really want to delete all your saved assessments? Say yes to delete them, or no to keep them.');
      case 'help':
        navigate('/settings#voice-commands');
        return done('You can say things like: open settings, play a song, search YouTube for something, play the second one, pause, close the video, next song, volume up, increase the pitch, new scenario, or end the drive. The full list is on the Settings page.');
      default:
        return undefined;
    }
  };

  const spokenError = (e) => (/YOUTUBE_API_KEY/.test(e.message)
    ? "YouTube search isn't set up yet. The YouTube key needs to be added to CARA's backend settings first."
    : e.message);

  const executeMedia = async (c, m) => {
    const title = (it) => it?.title || 'this video';
    // Never say "Playing ..." when YouTube cannot be reached (e.g. a network that blocks it).
    if (c.action === 'play' || c.action === 'pick') {
      try {
        await loadYouTubeApi();
      } catch (e) {
        return done(e.message);
      }
    }
    switch (c.action) {
      case 'play': {
        if (!c.query) {
          if (m.current && m.resume()) return done('Playing.');
          c = { ...c, query: c.kind === 'video' ? 'trending videos today' : 'top hits music' };
        }
        try {
          const it = await m.play(c.query, c.kind);
          return done(`Playing ${title(it)}.`);
        } catch (e) {
          return done(spokenError(e));
        }
      }
      case 'search': {
        try {
          const items = await m.search(c.query, c.kind);
          navigate(c.kind === 'music' ? '/apps/music' : '/apps/youtube');
          if (!items.length) return done(`I couldn't find anything for ${c.query}.`);
          return done(`I found ${items.length} ${c.kind === 'music' ? 'songs' : 'videos'} for ${c.query}. The first one is ${title(items[0])}. Say "play the first one", or another number.`);
        } catch (e) {
          return done(spokenError(e));
        }
      }
      case 'pick': {
        // the numbered list on screen: the YouTube app's home / channel / search, otherwise the play list
        const onYouTube = r.current.pathname.startsWith('/apps/youtube');
        const cards = onYouTube && m.browse?.cards;
        if (cards) {
          // subscriptions / playlists on screen: "open the second one" opens that channel or playlist
          const k = c.index < 0 ? cards.length - 1 : c.index;
          const card = cards[k];
          if (!card) return done(`There are only ${cards.length} here.`);
          try {
            if (m.browse.type === 'subscriptions') {
              const r2 = await m.openChannel({ id: card.id });
              return done(`Here is ${r2.channel.title}'s channel. Say "play the first one", or another number.`);
            }
            const v = await m.openMine('playlist', { id: card.id, title: card.title });
            return done(v.items.length ? `Your playlist ${card.title}, ${v.items.length} videos. Say "play the first one".` : `Your playlist ${card.title} has no videos that can be played here.`);
          } catch (e) {
            return done(spokenError(e));
          }
        }
        const list = onYouTube && m.browse?.items?.length ? m.browse.items : m.items;
        const n = list.length;
        if (!n) return done('There are no results yet. Say, for example, "search YouTube for cricket highlights".');
        const i = c.index < 0 ? n - 1 : c.index;
        if (i >= n) return done(`There are only ${n} videos here.`);
        return done(`Playing ${title(m.playIndex(i, list))}.`);
      }
      case 'googleSignIn':
        navigate('/apps/youtube');
        if (m.google?.connected) return done(`You're already signed in as ${m.google.account?.title}.`);
        if (!m.google?.configured) return done("Google sign-in isn't set up yet. The steps are in the backend README, then restart CARA.");
        // a sign-in window may only open from a press, so CARA shows the button instead
        return done(`Press "Sign in with Google" at the top of the YouTube screen. Google's own sign-in page opens; I never see your password.`);
      case 'googleSignOut':
        if (!m.google?.connected) return done("You're not signed in to YouTube.");
        try {
          await m.signOutGoogle();
          return done('Signed out of YouTube. CARA no longer has access to your account.');
        } catch (e) {
          return done(spokenError(e));
        }
      case 'mine':
      case 'myPlaylist': {
        navigate('/apps/youtube');
        if (!m.google?.connected) {
          return done(m.google?.configured
            ? 'Sign in with Google first: press "Sign in with Google" at the top of the YouTube screen.'
            : "Google sign-in isn't set up yet. The steps are in the backend README.");
        }
        try {
          if (c.action === 'myPlaylist') {
            const pl = await m.openMine('playlists');
            const want = c.name.toLowerCase();
            const hit = pl.cards.find((x) => x.title.toLowerCase() === want)
              ?? pl.cards.find((x) => x.title.toLowerCase().includes(want) || want.includes(x.title.toLowerCase()));
            if (!hit) return done(`I couldn't find a playlist called ${c.name}. Your playlists are on the screen.`);
            const v = await m.openMine('playlist', { id: hit.id, title: hit.title });
            if (!v.items.length) return done(`Your playlist ${hit.title} has no videos that can be played here.`);
            if (c.play) {
              await loadYouTubeApi().catch(() => null);
              return done(`Playing your playlist ${hit.title}: ${title(m.playIndex(0, v.items))}.`);
            }
            return done(`Your playlist ${hit.title}, ${v.items.length} videos. Say "play the first one".`);
          }
          const v = await m.openMine(c.what);
          if (c.what === 'subscriptions') {
            return done(v.cards.length ? `You're subscribed to ${v.cards.length} channels. Say "open" and a number.` : "This account isn't subscribed to any channels.");
          }
          if (c.what === 'playlists') {
            return done(v.cards.length ? `You have ${v.cards.length} playlists. Say "open" and a number.` : 'This account has no playlists.');
          }
          if (!v.items.length) return done('No liked videos that can be played here.');
          if (c.play) {
            await loadYouTubeApi().catch(() => null);
            return done(`Playing your liked videos: ${title(m.playIndex(0, v.items))}.`);
          }
          return done(`Your liked videos, ${v.items.length} of them. Say "play the first one".`);
        } catch (e) {
          return done(spokenError(e));
        }
      }
      case 'home': {
        navigate('/apps/youtube');
        try {
          const all = await m.openHome();
          return done(all.length
            ? `Here is YouTube: what's trending now. Say "play" and a number, open a channel, or search for something.`
            : "YouTube's trending list is empty right now. Search for something instead.");
        } catch (e) {
          return done(spokenError(e));
        }
      }
      case 'channel': {
        navigate('/apps/youtube');
        try {
          const r2 = await m.openChannel({ q: c.query });
          const n = r2.items.length;
          return done(n
            ? `Here is ${r2.channel.title}'s channel, with ${n} recent videos. The newest is ${title(r2.items[0])}. Say "play the first one", or another number.`
            : `I opened ${r2.channel.title}'s channel, but none of its recent videos can be played here.`);
        } catch (e) {
          return done(spokenError(e));
        }
      }
      case 'resume':
        return m.resume() ? done('Playing.') : done('Nothing is playing right now. Say "play" and a song name.');
      case 'close': {
        const had = !!m.current;
        m.stop();
        const inApp = r.current.pathname.startsWith('/apps');
        if (inApp) navigate('/overview');
        if (!had && !inApp) return done('Nothing is open right now.');
        return done(inApp ? 'Closed. Back to the Overview.' : 'Closed.');
      }
      default:
        break;
    }
    if (!m.current) return done('Nothing is playing right now.');
    switch (c.action) {
      case 'pause':
        m.pause();
        return done('Paused.');
      case 'stop':
        m.stop();
        return done('Stopped.');
      case 'next': {
        const it = await m.next();
        return done(it ? `Next: ${title(it)}.` : 'That was the last one. Search for something new.');
      }
      case 'prev': {
        const it = m.prev();
        return done(it ? `Back to ${title(it)}.` : 'This is the first one.');
      }
      case 'restart':
        m.restart();
        return done('From the start.');
      case 'volume':
        return done(`Volume ${c.value != null ? m.setVolume(c.value) : m.changeVolume(c.delta)} percent.`);
      case 'mute':
        m.mute(c.on);
        return done(c.on ? 'Muted.' : 'Sound is back on.');
      case 'size':
        m.setSize(c.size);
        return done(c.size === 'large' ? 'Making it bigger.' : 'Making it smaller.');
      case 'nowPlaying':
        return done(`This is ${title(m.current)}${m.current.channel ? `, from ${m.current.channel}` : ''}.`);
      default:
        return undefined;
    }
  };

  const confirmPending = async (yes) => {
    const p = pending.current;
    pending.current = null;
    if (p?.type === 'clearHistory') {
      if (!yes) return done("Okay, I'll keep your history.");
      await clearAssessments();
      return done('Done. Your saved assessments are deleted.');
    }
    return undefined;
  };

  // One driver message -> a command (fixed rules) or CARA's reply (+ screen focus; + re-assessment when the driver
  // reported a different mood).
  const respond = async (text) => {
    if (pending.current) {
      const yes = parseConfirm(text);
      if (yes !== null) {
        add({ role: 'user', content: text, command: true });
        await confirmPending(yes);
        return;
      }
      pending.current = null;
    }
    const cmds = parseCommands(text);
    if (cmds) {
      add({ role: 'user', content: text, command: true });
      for (const c of cmds) {
        try {
          await execute(c); // eslint-disable-line no-await-in-loop
        } catch (e) {
          await done(`Sorry, that didn't work: ${e.message.replace(/^API error \d+: /, '')}`); // eslint-disable-line no-await-in-loop
        }
      }
      return;
    }
    add({ role: 'user', content: text });
    const snap = r.current.snapshot;
    // Commands and their confirmations are not part of the conversation the LLM sees.
    const history = r.current.messages.filter((m) => !m.command && m.source !== 'command' && (m.source !== 'script' || m.role === 'user'));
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
      // While music or a video plays, the microphone also hears it (lyrics end up in the transcript). Only the driver's
      // request is kept: what follows "CARA", or a clear player control such as "close the video" or "pause".
      if (text && r.current.media.isPlaying()) {
        // the recogniser's other guesses too: the first one may be the lyrics, a later one the driver
        const found = [text, ...s.alternatives()].map(findCommandInNoise).find((f) => f?.commands) ?? findCommandInNoise(text);
        if (!found) continue;
        if (found.commands) text = found.text;
        else if (found.chat) text = found.chat;
        else {
          // just "CARA": turn the music down and listen for the request
          const md = r.current.media;
          md.duck(true);
          try {
            await run(() => say('Yes?'));
            if (t !== token.current) return;
            text = await s.listen().catch(() => '');
          } finally {
            md.duck(false);
          }
          if (t !== token.current) return;
          if (!text) continue;
          const f = findCommandInNoise(`cara ${text}`); // the quieter music can still leak into the transcript
          if (f?.commands) text = f.text;
        }
      }
      // The recogniser's first guess is not a command but another guess is ("paws" / "pause"): use that one.
      if (text && !r.current.media.isPlaying() && !parseCommands(text)) text = s.alternatives().find((a) => parseCommands(a)) ?? text;
      if (!text) {
        // never stop listening or check in while a song or video is open (playing or paused: "continue" must work)
        if (r.current.media.current) continue;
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
