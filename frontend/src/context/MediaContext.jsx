import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  youtubeAccount, youtubeChannel, youtubeConnect, youtubeDisconnect, youtubeHome, youtubeMine, youtubeSearch, youtubeStatus,
} from '../api/caraApi';
import { useAuth } from './AuthContext';
import { PLAYER_ERRORS, loadYouTubeApi, videoIdFrom } from '../utils/youtube';

// CARA's Apps (YouTube and Music): ONE YouTube player that lives above every screen, so a song or video keeps playing
// while the driver moves between screens or talks to CARA. Music = YouTube searches in YouTube's Music category.
// The player is YouTube's own embedded player (IFrame Player API); it is never hidden while it plays (YouTube's rules
// for embedded players). While CARA speaks, the volume is lowered ("ducking") and restored afterwards.
// Music results come from the backend as ONE ENTRY PER SONG (official version first), each with `song` (a key that is
// the same for every upload of that song), `more` (what to search for more like it: the artist's songs, or the film's)
// and `alts` (other uploads of the same song). So "next" plays a different song; when the list runs out, more songs
// are fetched with `more`, skipping songs already played; if a video refuses to play, its spare upload is tried.

const MediaContext = createContext(null);
const VOLUME_KEY = 'cara.media.volume';
const DUCK = 0.15; // volume while CARA speaks: 15 % of the driver's level

export function MediaProvider({ children }) {
  const { signedIn } = useAuth();
  const [items, setItems] = useState([]); // last search results = the play list
  const [index, setIndex] = useState(-1);
  const [current, setCurrent] = useState(null); // {id, title, channel, thumbnail}
  const [status, setStatus] = useState('idle'); // idle | loading | playing | paused | buffering | ended | error
  const [error, setError] = useState(null);
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState('music');
  const [searching, setSearching] = useState(false);
  const [size, setSize] = useState('small');
  const [volume, setVolumeState] = useState(() => Number(localStorage.getItem(VOLUME_KEY)) || 70);
  const [muted, setMuted] = useState(false);
  const [searchEnabled, setSearchEnabled] = useState(null);
  const [nonce, setNonce] = useState(0); // bump to (re)load the current video
  // What the YouTube app shows (separate from the play queue `items`, so browsing never changes "next song"):
  // { type: 'home' | 'search' | 'channel', title, items, sections?, channels?, channel? }
  const [browse, setBrowse] = useState(null);
  const [browsing, setBrowsing] = useState(false);
  // Google sign-in for "My YouTube": { configured, connected, account: { title, handle, thumbnail } }
  const [google, setGoogle] = useState(null);

  const host = useRef(null);
  const player = useRef(null);
  const ducked = useRef(0); // > 0 while CARA is speaking or listening for a command
  const s = useRef({});
  s.current = { items, index, current, status, volume, muted, kind };
  const played = useRef(new Set()); // songs played since the last search (so "more" never repeats them)
  const moreTried = useRef(new Set()); // "more" searches already used for this list

  useEffect(() => {
    if (!signedIn) return;
    youtubeStatus().then((r) => setSearchEnabled(r.search_enabled)).catch(() => setSearchEnabled(null));
    youtubeAccount().then(setGoogle).catch(() => setGoogle(null));
  }, [signedIn]);

  const applyVolume = useCallback(() => {
    const p = player.current;
    if (!p?.setVolume) return;
    const { volume: v, muted: m } = s.current;
    if (m) p.mute?.();
    else p.unMute?.();
    p.setVolume(Math.round(ducked.current > 0 ? v * DUCK : v));
  }, []);

  const playIndex = useCallback((i, list = s.current.items) => {
    const n = list.length;
    if (!n) return null;
    const k = i < 0 ? n - 1 : i;
    if (k >= n) return null;
    if (list !== s.current.items) {
      setItems(list); // playing from a list on screen: it becomes the play queue
      setKind(list[k].song ? 'music' : 'video');
      played.current = new Set();
      moreTried.current = new Set();
    }
    setIndex(k);
    setCurrent(list[k]);
    if (list[k].song) played.current.add(list[k].song);
    setError(null);
    setStatus('loading');
    setNonce((x) => x + 1);
    return list[k];
  }, []);

  // More songs like the current list: the `more` search of the current song first, then of the others.
  const moreSongs = useCallback(async () => {
    const { items: list, index: i } = s.current;
    const queries = [list[i], ...list.slice().reverse()].map((x) => x?.more).filter(Boolean);
    const seen = new Set([...played.current, ...list.map((x) => x.song)]);
    for (const q of [...new Set(queries)]) {
      if (moreTried.current.has(q.toLowerCase())) continue;
      moreTried.current.add(q.toLowerCase());
      try {
        const r = await youtubeSearch(q, 'music'); // eslint-disable-line no-await-in-loop
        const fresh = r.items.filter((x) => x.song && !seen.has(x.song) && !list.some((y) => y.id === x.id));
        if (fresh.length) return fresh;
      } catch {
        return [];
      }
    }
    return [];
  }, []);

  // Resolves with the item now playing, or null when there is nothing after this one.
  const next = useCallback(async () => {
    const { index: i, items: list, kind: k } = s.current;
    if (i + 1 < list.length) return playIndex(i + 1);
    if (k !== 'music' || !list.length) return null;
    const fresh = await moreSongs();
    if (!fresh.length || s.current.items !== list) return null; // nothing new, or the driver searched meanwhile
    const all = [...list, ...fresh];
    setItems(all);
    return playIndex(i + 1, all);
  }, [playIndex, moreSongs]);

  // A video that refuses to play inside other sites: try another upload of the same song first.
  const tryAlternative = useCallback(() => {
    const { current: cur, index: i, items: list } = s.current;
    if (!cur?.alts?.length) return false;
    const [alt, ...rest] = cur.alts;
    const swapped = { ...cur, ...alt, alts: rest };
    if (list[i]?.id === cur.id) setItems(list.map((x, j) => (j === i ? swapped : x)));
    setCurrent(swapped);
    setStatus('loading');
    setNonce((x) => x + 1);
    return true;
  }, []);

  const prev = useCallback(() => {
    const { index: i } = s.current;
    return i > 0 ? playIndex(i - 1) : null;
  }, [playIndex]);

  // Load or switch the video whenever `current` / `nonce` changes (the host element is visible by then).
  useEffect(() => {
    if (!current) return undefined;
    let cancelled = false;
    (async () => {
      try {
        const YT = await loadYouTubeApi();
        if (cancelled) return;
        if (player.current) {
          player.current.loadVideoById(current.id);
          return;
        }
        // YouTube replaces the element it is given with its iframe: give it one React does not manage.
        const el = document.createElement('div');
        host.current.appendChild(el);
        player.current = new YT.Player(el, {
          width: '100%',
          height: '100%',
          videoId: current.id,
          playerVars: { autoplay: 1, playsinline: 1, rel: 0, modestbranding: 1, origin: window.location.origin },
          events: {
            onReady: (e) => {
              applyVolume();
              e.target.playVideo();
            },
            onStateChange: (e) => {
              const st = { 0: 'ended', 1: 'playing', 2: 'paused', 3: 'buffering' }[e.data];
              if (st === 'playing') {
                applyVolume();
                const t = e.target.getVideoData?.()?.title;
                if (t) setCurrent((c) => (c && !c.title ? { ...c, title: t, channel: e.target.getVideoData().author ?? '' } : c));
              }
              if (st === 'ended') {
                next().then((it) => {
                  if (!it) setStatus('ended');
                });
                return;
              }
              if (st) setStatus(st);
            },
            onError: (e) => {
              const why = PLAYER_ERRORS[e.data] ?? `The video could not be played (error ${e.data}).`;
              if (tryAlternative()) return;
              next().then((it) => {
                if (!it) {
                  setStatus('error');
                  setError(why);
                }
              });
            },
          },
        });
      } catch (e) {
        setStatus('error');
        setError(e.message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [current?.id, nonce]); // eslint-disable-line react-hooks/exhaustive-deps

  const search = useCallback(async (q, k = 'video') => {
    const text = String(q ?? '').trim();
    if (!text) throw new Error('Say or type what to search for.');
    setQuery(text);
    setKind(k);
    played.current = new Set();
    moreTried.current = new Set();
    setError(null);
    const id = videoIdFrom(text);
    if (id) {
      const list = [{ id, title: '', channel: 'YouTube link', thumbnail: `https://i.ytimg.com/vi/${id}/mqdefault.jpg` }];
      setItems(list);
      return list;
    }
    setSearching(true);
    try {
      const r = await youtubeSearch(text, k);
      setItems(r.items);
      if (k === 'video') setBrowse({ type: 'search', title: `Results for "${text}"`, items: r.items, channels: r.channels ?? [] });
      return r.items;
    } catch (e) {
      const msg = e.message.replace(/^API error \d+: /, '');
      setError(msg);
      if (e.status === 503) setSearchEnabled(false);
      throw new Error(msg);
    } finally {
      setSearching(false);
    }
  }, []);

  // The YouTube app's home: trending in the driver's country. Numbered straight through the sections, so
  // "play the fifth one" works across them. Loaded again only when asked (the server caches it for 30 minutes).
  const openHome = useCallback(async () => {
    setBrowsing(true);
    setError(null);
    try {
      const r = await youtubeHome();
      const sections = r.sections ?? [];
      const all = sections.flatMap((x) => x.items);
      setBrowse({ type: 'home', title: 'Home', items: all, sections });
      return all;
    } catch (e) {
      const msg = e.message.replace(/^API error \d+: /, '');
      if (e.status === 503) setSearchEnabled(false);
      throw new Error(msg);
    } finally {
      setBrowsing(false);
    }
  }, []);

  // A channel's page, by name ("T-Series") or by id (a channel card from a search).
  const openChannel = useCallback(async ({ q, id }) => {
    setBrowsing(true);
    try {
      const r = await youtubeChannel({ q, id });
      setBrowse({ type: 'channel', title: r.channel.title, items: r.items, channel: r.channel });
      return r;
    } catch (e) {
      throw new Error(e.message.replace(/^API error \d+: /, ''));
    } finally {
      setBrowsing(false);
    }
  }, []);

  const clean = (e) => new Error(e.message.replace(/^API error \d+: /, ''));

  // "Sign in with Google": Google's own page opens in a small window (CARA never sees the password). CARA then
  // checks every 2 seconds, for up to 5 minutes, until the sign-in has arrived. Must start from a click (pop-ups).
  const signInGoogle = useCallback(async () => {
    const { url } = await youtubeConnect().catch((e) => { throw clean(e); });
    const w = window.open(url, 'cara-google-sign-in', 'width=520,height=700');
    if (!w) throw new Error('The sign-in window was blocked. Press "Sign in with Google" again.');
    const until = Date.now() + 5 * 60 * 1000;
    while (Date.now() < until) {
      await new Promise((r) => setTimeout(r, 2000)); // eslint-disable-line no-await-in-loop
      const st = await youtubeAccount().catch(() => null); // eslint-disable-line no-await-in-loop
      if (st?.connected) {
        setGoogle(st);
        return st;
      }
      if (w.closed) {
        // the window closed (it closes itself after signing in): one last look, then stop
        const last = await youtubeAccount().catch(() => null); // eslint-disable-line no-await-in-loop
        if (last) setGoogle(last);
        if (last?.connected) return last;
        throw new Error('Sign-in was not finished.');
      }
    }
    throw new Error('Sign-in took too long. Press "Sign in with Google" again.');
  }, []);

  const signOutGoogle = useCallback(async () => {
    await youtubeDisconnect().catch((e) => { throw clean(e); });
    setGoogle((g) => ({ ...(g ?? {}), connected: false, account: null }));
    setBrowse((b) => (b && ['subscriptions', 'playlists', 'liked', 'playlist'].includes(b.type) ? null : b));
  }, []);

  // The signed-in driver's own YouTube: subscriptions (channels), playlists, liked videos, one playlist.
  const openMine = useCallback(async (what, { id, title } = {}) => {
    setBrowsing(true);
    try {
      const r = await youtubeMine(what, id);
      const view = {
        subscriptions: { type: 'subscriptions', title: 'Subscriptions', items: [], cards: r.channels },
        playlists: { type: 'playlists', title: 'Playlists', items: [], cards: r.playlists },
        liked: { type: 'liked', title: 'Liked videos', items: r.items },
        playlist: { type: 'playlist', title: title || 'Playlist', items: r.items },
      }[what];
      setBrowse(view);
      return view;
    } catch (e) {
      if (e.status === 401) youtubeAccount().then(setGoogle).catch(() => {});
      throw clean(e);
    } finally {
      setBrowsing(false);
    }
  }, []);

  const play = useCallback(async (q, k = 'music') => {
    const list = await search(q, k);
    if (!list.length) throw new Error(`I couldn't find anything for "${q}".`);
    return playIndex(0, list);
  }, [search, playIndex]);

  const pause = useCallback(() => player.current?.pauseVideo?.(), []);
  const resume = useCallback(() => {
    if (!s.current.current) return false;
    if (s.current.status === 'ended' || s.current.status === 'error') playIndex(s.current.index);
    else player.current?.playVideo?.();
    return true;
  }, [playIndex]);
  const stop = useCallback(() => {
    player.current?.stopVideo?.();
    setCurrent(null);
    setStatus('idle');
    setSize('small');
  }, []);
  const restart = useCallback(() => {
    player.current?.seekTo?.(0, true);
    player.current?.playVideo?.();
  }, []);
  const setVolume = useCallback((v) => {
    const value = Math.max(0, Math.min(100, Math.round(v)));
    s.current.volume = value;
    setVolumeState(value);
    localStorage.setItem(VOLUME_KEY, String(value));
    if (value > 0 && s.current.muted) {
      s.current.muted = false;
      setMuted(false);
    }
    applyVolume();
    return value;
  }, [applyVolume]);
  const changeVolume = useCallback((d) => setVolume(s.current.volume + d), [setVolume]);
  const mute = useCallback((on) => {
    s.current.muted = on;
    setMuted(on);
    applyVolume();
  }, [applyVolume]);
  // While CARA talks: quieter, then back to the driver's level.
  // (a counter, so nested "CARA is talking" moments never restore the volume too early)
  const duck = useCallback((on) => {
    ducked.current = Math.max(0, ducked.current + (on ? 1 : -1));
    applyVolume();
  }, [applyVolume]);
  const isPlaying = useCallback(() => !!s.current.current && ['playing', 'buffering', 'loading'].includes(s.current.status), []);

  // Signing out stops the music.
  useEffect(() => {
    if (!signedIn) stop();
  }, [signedIn, stop]);

  const value = useMemo(
    () => ({
      items, index, current, status, error, query, kind, searching, size, volume, muted, searchEnabled,
      search, play, playIndex, next, prev, pause, resume, stop, restart, setVolume, changeVolume, mute, duck, setSize,
      isPlaying, browse, browsing, openHome, openChannel, google, signInGoogle, signOutGoogle, openMine,
    }),
    [items, index, current, status, error, query, kind, searching, size, volume, muted, searchEnabled, search, play,
      playIndex, next, prev, pause, resume, stop, restart, setVolume, changeVolume, mute, duck, isPlaying, browse, browsing,
      openHome, openChannel, google, signInGoogle, signOutGoogle, openMine],
  );

  return (
    <MediaContext.Provider value={value}>
      {children}
      <MediaDock media={value} host={host} />
    </MediaContext.Provider>
  );
}

const Btn = ({ icon, label, onClick, disabled }) => (
  <button
    type="button"
    onClick={onClick}
    disabled={disabled}
    aria-label={label}
    title={label}
    className="w-8 h-8 rounded-full flex items-center justify-center text-on-surface hover:bg-surface-container-high disabled:opacity-40"
  >
    <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{icon}</span>
  </button>
);

// The player itself: bottom-left of the screen (CARA's voice indicator is bottom-right). Small or large.
function MediaDock({ media: m, host }) {
  const { pathname } = useLocation();
  const visible = !!m.current;
  const sidebar = pathname !== '/' && pathname !== '/login';
  const large = m.size === 'large';
  const place = large
    ? `bottom-24 ${sidebar ? 'lg:left-[19rem]' : 'lg:left-8'} left-4 w-[min(960px,calc(100vw-2rem))] ${sidebar ? 'lg:w-[min(960px,calc(100vw-22rem))]' : ''}`
    : `bottom-5 ${sidebar ? 'lg:left-[19rem]' : ''} left-4 w-[320px] max-w-[calc(100vw-2rem)]`;
  const playing = m.status === 'playing' || m.status === 'buffering' || m.status === 'loading';
  return (
    <section
      aria-label="Now playing"
      className={`fixed z-40 ${place} ${visible ? '' : 'hidden'} rounded-2xl overflow-hidden bg-surface-container-lowest/95 backdrop-blur-xl border border-primary-container/30 shadow-[0_8px_30px_rgba(0,0,0,0.6)]`}
    >
      <div className="relative w-full aspect-video bg-black">
        <div ref={host} className="absolute inset-0 w-full h-full [&_iframe]:w-full [&_iframe]:h-full" />
      </div>
      <div className="flex items-center gap-1 px-2 py-1.5">
        <div className="min-w-0 flex-1 px-1">
          <div className="text-xs text-on-surface font-semibold truncate" title={m.current?.title}>{m.current?.title || 'Loading…'}</div>
          <div className="text-[10px] text-on-surface-variant truncate">
            {m.error ? m.error : `${m.current?.channel ?? ''}${m.items.length > 1 ? ` • ${m.index + 1} of ${m.items.length}` : ''}`}
          </div>
        </div>
        <Btn icon="skip_previous" label="Previous" onClick={m.prev} disabled={m.index <= 0} />
        <Btn icon={playing ? 'pause' : 'play_arrow'} label={playing ? 'Pause' : 'Play'} onClick={playing ? m.pause : m.resume} />
        <Btn icon="skip_next" label="Next" onClick={() => m.next()} disabled={m.index + 1 >= m.items.length && !(m.kind === 'music' && m.current?.more)} />
        <Btn icon={m.muted ? 'volume_off' : 'volume_down'} label={m.muted ? 'Unmute' : 'Volume down'} onClick={() => (m.muted ? m.mute(false) : m.changeVolume(-15))} />
        <Btn icon="volume_up" label="Volume up" onClick={() => m.changeVolume(15)} />
        <Btn icon={large ? 'close_fullscreen' : 'open_in_full'} label={large ? 'Smaller' : 'Bigger'} onClick={() => m.setSize(large ? 'small' : 'large')} />
        <Link to={m.kind === 'music' ? '/apps/music' : '/apps/youtube'} aria-label="Open the app" title="Open the app" className="w-8 h-8 rounded-full flex items-center justify-center text-on-surface hover:bg-surface-container-high">
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">queue_music</span>
        </Link>
        <Btn icon="close" label="Stop" onClick={m.stop} />
      </div>
    </section>
  );
}

export function useMedia() {
  const ctx = useContext(MediaContext);
  if (!ctx) throw new Error('useMedia must be used inside <MediaProvider>');
  return ctx;
}
