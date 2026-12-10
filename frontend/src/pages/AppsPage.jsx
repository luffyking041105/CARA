import { useEffect, useRef, useState } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';
import { useMedia } from '../context/MediaContext';
import StatusTag from '../components/common/StatusTag';

// Apps: YouTube and Music. Search by typing or by voice ("CARA, play ..."), paste a YouTube link, then pick a result.
// The YouTube app has its own home (what is trending in the driver's country), channel cards in search results and
// channel pages ("open the T-Series channel"). YouTube's real website cannot be shown inside another app (YouTube
// forbids it), and its personalised home page is not available to apps, so this home is built from YouTube's
// official Data API. The player stays at the bottom of every screen while it plays.
const APPS = {
  youtube: { label: 'YouTube', icon: 'smart_display', kind: 'video', placeholder: 'Search videos or channels, or paste a YouTube link', say: ['Open YouTube home', 'Open the T-Series channel', 'Search YouTube for cricket highlights', 'Play the second one', 'Make the video bigger'] },
  music: { label: 'Music', icon: 'library_music', kind: 'music', placeholder: 'Search a song, artist or album', say: ['Play Shape of You', 'Play songs by A. R. Rahman', 'Next song', 'Pause / Continue', 'Volume up'] },
};

const clock = (secs) => {
  if (!secs) return null;
  const h = Math.floor(secs / 3600);
  const m = Math.floor((secs % 3600) / 60);
  const s = String(secs % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
};

function VideoCard({ it, n, now, onPlay }) {
  return (
    <button
      type="button"
      onClick={onPlay}
      className={`text-left rounded-xl overflow-hidden bg-surface-container-low border transition hover:border-primary/60 ${now ? 'border-primary ring-2 ring-primary/40' : 'border-surface-container-high'}`}
    >
      <div className="relative aspect-video bg-black">
        {it.thumbnail && <img src={it.thumbnail} alt="" loading="lazy" className="w-full h-full object-cover" />}
        <span className="absolute top-2 left-2 px-2 py-0.5 rounded-md bg-black/70 text-white text-[11px] font-mono">{n}</span>
        {clock(it.seconds) && <span className="absolute bottom-2 left-2 px-1.5 py-0.5 rounded bg-black/75 text-white text-[10px] font-mono">{clock(it.seconds)}</span>}
        {now && <span className="absolute bottom-2 right-2 px-2 py-0.5 rounded-md bg-primary-container text-on-primary-container text-[11px] font-semibold">Now playing</span>}
      </div>
      <div className="p-3 flex flex-col gap-0.5">
        <span className="text-sm text-on-surface font-medium line-clamp-2">{it.title || 'YouTube video'}</span>
        <span className="text-xs text-on-surface-variant truncate">{it.channel}{it.views ? ` • ${it.views} views` : ''}</span>
      </div>
    </button>
  );
}

function VideoGrid({ list, offset = 0, all, m }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
      {list.map((it, j) => {
        const i = offset + j;
        return (
          <VideoCard
            key={`${it.id}-${i}`}
            it={it}
            n={i + 1}
            now={m.current?.id === it.id}
            onPlay={() => m.playIndex(i, all)}
          />
        );
      })}
    </div>
  );
}

function ChannelHeader({ c }) {
  return (
    <div className="flex items-center gap-4 rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-4">
      {c.thumbnail && <img src={c.thumbnail} alt="" className="w-16 h-16 rounded-full object-cover" />}
      <div className="min-w-0 flex flex-col gap-0.5">
        <h2 className="text-lg text-on-surface font-bold truncate">{c.title}</h2>
        <span className="text-xs text-on-surface-variant">
          {[c.handle, c.subscribers && `${c.subscribers} subscribers`, c.videos && `${c.videos} videos`].filter(Boolean).join(' • ')}
        </span>
        {c.description && <p className="text-xs text-on-surface-variant line-clamp-2 mt-1">{c.description}</p>}
      </div>
    </div>
  );
}

// Channels (subscriptions) or playlists, numbered like videos so "open the second one" works by voice.
function CardGrid({ cards, onOpen, round }) {
  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-5 gap-4">
      {cards.map((c, i) => (
        <button
          key={c.id}
          type="button"
          onClick={() => onOpen(c)}
          className="relative text-left rounded-xl bg-surface-container-low border border-surface-container-high p-3 hover:border-primary/60 flex flex-col items-center gap-2"
        >
          <span className="absolute top-2 left-2 px-2 py-0.5 rounded-md bg-black/70 text-white text-[11px] font-mono">{i + 1}</span>
          {c.thumbnail ? (
            <img src={c.thumbnail} alt="" loading="lazy" className={round ? 'w-20 h-20 rounded-full object-cover' : 'w-full aspect-video rounded-lg object-cover'} />
          ) : (
            <span className="material-symbols-outlined text-[40px] text-on-surface-variant" aria-hidden="true">playlist_play</span>
          )}
          <span className="text-sm text-on-surface font-medium text-center line-clamp-2">{c.title}</span>
          {c.count != null && <span className="text-[11px] text-on-surface-variant">{c.count} videos</span>}
        </button>
      ))}
    </div>
  );
}

// "Sign in with Google" (read-only): Google's own page opens in a small window. Shown only when it is set up.
function GoogleAccount({ m, onProblem }) {
  const [busy, setBusy] = useState(false);
  const g = m.google;
  if (!g) return null;
  if (!g.configured) {
    return <span className="text-[11px] text-on-surface-variant ml-auto">Sign in with Google: not set up yet (backend/README.md)</span>;
  }
  const run = (fn) => async () => {
    setBusy(true);
    onProblem(null);
    try {
      await fn();
    } catch (e) {
      onProblem(e.message);
    } finally {
      setBusy(false);
    }
  };
  if (!g.connected) {
    return (
      <button type="button" disabled={busy} onClick={run(m.signInGoogle)} className="ml-auto flex items-center gap-2 px-3 py-1.5 rounded-lg bg-surface-container-high text-on-surface text-sm font-semibold border border-outline-variant hover:border-primary/60 disabled:opacity-60">
        <span className="material-symbols-outlined text-[18px]" aria-hidden="true">login</span>
        {busy ? 'Waiting for Google…' : 'Sign in with Google'}
      </button>
    );
  }
  return (
    <span className="ml-auto flex items-center gap-2 text-xs text-on-surface-variant">
      {g.account?.thumbnail && <img src={g.account.thumbnail} alt="" className="w-6 h-6 rounded-full" />}
      <span className="text-on-surface font-semibold truncate max-w-[10rem]">{g.account?.title}</span>
      <button type="button" disabled={busy} onClick={run(m.signOutGoogle)} className="underline hover:text-on-surface disabled:opacity-60">Sign out</button>
    </span>
  );
}

function YouTubeBrowser({ m, onProblem }) {
  const b = m.browse;
  const tried = useRef(false);
  // Opening the YouTube app shows its home once (voice "open YouTube" lands here too).
  useEffect(() => {
    if (b || tried.current || m.searchEnabled === false) return;
    tried.current = true;
    m.openHome().catch((e) => onProblem(e.message));
  }, [b, m.searchEnabled]); // eslint-disable-line react-hooks/exhaustive-deps

  const openChannel = (id) => m.openChannel({ id }).catch((e) => onProblem(e.message));
  const home = () => m.openHome().catch((e) => onProblem(e.message));
  const mine = (what, extra) => m.openMine(what, extra).catch((e) => onProblem(e.message));
  const connected = !!m.google?.connected;
  const tab = (key, icon, label, onClick) => (
    <button
      key={key}
      type="button"
      onClick={onClick}
      className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg border ${b?.type === key ? 'bg-primary/15 text-primary border-primary/40' : 'text-on-surface-variant border-outline-variant hover:text-on-surface'}`}
    >
      <span className="material-symbols-outlined text-[18px]" aria-hidden="true">{icon}</span>
      {label}
    </button>
  );
  const mineTabs = ['home', 'subscriptions', 'playlists', 'liked'];

  if (!b) {
    return (
      <section className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-lg text-sm text-on-surface-variant">
        {m.browsing ? 'Loading YouTube…' : 'Search YouTube, or say “open YouTube home”.'}
      </section>
    );
  }

  return (
    <section aria-label={`YouTube: ${b.title}`} className="flex flex-col gap-4">
      <nav className="flex flex-wrap items-center gap-2 text-sm" aria-label="YouTube">
        {tab('home', 'home', 'Home', home)}
        {connected && tab('subscriptions', 'subscriptions', 'Subscriptions', () => mine('subscriptions'))}
        {connected && tab('playlists', 'video_library', 'Playlists', () => mine('playlists'))}
        {connected && tab('liked', 'thumb_up', 'Liked', () => mine('liked'))}
        {!mineTabs.includes(b.type) && (
          <>
            <span className="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden="true">chevron_right</span>
            <span className="text-on-surface font-semibold truncate">{b.title}</span>
          </>
        )}
        {m.browsing && <span className="text-xs text-on-surface-variant ml-2">Loading…</span>}
        <GoogleAccount m={m} onProblem={onProblem} />
      </nav>

      {b.type === 'channel' && b.channel && <ChannelHeader c={b.channel} />}

      {b.type === 'search' && b.channels?.length > 0 && (
        <div className="flex flex-wrap gap-3" aria-label="Channels">
          {b.channels.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => openChannel(c.id)}
              className="flex items-center gap-3 rounded-xl bg-surface-container-low border border-surface-container-high px-3 py-2 hover:border-primary/60 text-left max-w-xs"
            >
              {c.thumbnail && <img src={c.thumbnail} alt="" className="w-10 h-10 rounded-full object-cover" />}
              <span className="min-w-0">
                <span className="block text-sm text-on-surface font-semibold truncate">{c.title}</span>
                <span className="block text-[11px] text-on-surface-variant">Channel • open</span>
              </span>
            </button>
          ))}
        </div>
      )}

      {b.type === 'subscriptions' || b.type === 'playlists' ? (
        b.cards.length ? (
          <CardGrid
            cards={b.cards}
            round={b.type === 'subscriptions'}
            onOpen={(c) => (b.type === 'subscriptions' ? openChannel(c.id) : mine('playlist', { id: c.id, title: c.title }))}
          />
        ) : (
          <p className="text-sm text-on-surface-variant">{b.type === 'subscriptions' ? 'No subscriptions on this account.' : 'No playlists on this account.'}</p>
        )
      ) : b.type === 'home' ? (
        b.sections.map((sec, k) => {
          const offset = b.sections.slice(0, k).reduce((n, x) => n + x.items.length, 0);
          return (
            <div key={sec.title} className="flex flex-col gap-3">
              <h2 className="text-base text-on-surface font-semibold">{sec.title}</h2>
              <VideoGrid list={sec.items} offset={offset} all={b.items} m={m} />
            </div>
          );
        })
      ) : b.items.length ? (
        <VideoGrid list={b.items} all={b.items} m={m} />
      ) : (
        <p className="text-sm text-on-surface-variant">No videos that can be played here.</p>
      )}
      <p className="text-[11px] text-on-surface-variant">
        Numbers are what to say: “play the third one”. While a video plays, start with “CARA, …” for anything else.
      </p>
    </section>
  );
}

export default function AppsPage() {
  const { app } = useParams();
  const m = useMedia();
  const cfg = APPS[app];
  const [text, setText] = useState('');
  const [problem, setProblem] = useState(null);

  // Show the last search of this app's kind when coming back (voice searches land here too).
  useEffect(() => {
    if (cfg && m.kind === cfg.kind) setText(m.query);
  }, [app]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!app) return <Navigate to="/apps/youtube" replace />;
  if (!cfg) return <Navigate to="/apps/youtube" replace />;

  const results = m.kind === cfg.kind ? m.items : [];
  const submit = async (e) => {
    e.preventDefault();
    setProblem(null);
    try {
      const items = await m.search(text, cfg.kind);
      if (!items.length) setProblem('No results. Try other words.');
      else if (items.length === 1 && items[0].channel === 'YouTube link') m.playIndex(0, items);
    } catch (err) {
      setProblem(err.message);
    }
  };

  return (
    <div className="flex flex-col gap-space-lg max-w-6xl">
      <header className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-bold text-on-surface">Apps</h1>
          <StatusTag kind="backend">YouTube Data API; YouTube's own player</StatusTag>
        </div>
        <div className="flex gap-2" role="tablist" aria-label="Apps">
          {Object.entries(APPS).map(([key, a]) => (
            <Link
              key={key}
              to={`/apps/${key}`}
              role="tab"
              aria-selected={key === app}
              className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-semibold border transition-colors ${
                key === app ? 'bg-primary/15 text-primary border-primary/40' : 'text-on-surface-variant border-outline-variant hover:text-on-surface'
              }`}
            >
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{a.icon}</span>
              {a.label}
            </Link>
          ))}
        </div>
      </header>

      {m.searchEnabled === false && (
        <p className="text-xs rounded-xl px-4 py-3 bg-secondary-container/20 border border-secondary/30 text-on-surface leading-relaxed">
          Search is not set up yet: a free YouTube Data API key has to be added as <code className="font-mono">YOUTUBE_API_KEY</code> in{' '}
          <code className="font-mono">backend/.env</code> (steps in <code className="font-mono">backend/README.md</code>), then CARA restarted. Until then you can paste a YouTube link here.
        </p>
      )}

      <form onSubmit={submit} className="flex gap-2">
        <label className="sr-only" htmlFor="apps-search">{cfg.placeholder}</label>
        <input
          id="apps-search"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={cfg.placeholder}
          maxLength={200}
          className="flex-1 rounded-xl bg-surface-container px-4 py-3 text-sm text-on-surface border border-surface-container-highest focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/30"
        />
        <button type="submit" disabled={!text.trim() || m.searching} className="px-5 rounded-xl bg-primary-container text-on-primary-container text-sm font-semibold flex items-center gap-1.5 disabled:opacity-50">
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">search</span>
          {m.searching ? 'Searching…' : 'Search'}
        </button>
      </form>
      {problem && <p role="alert" className="text-xs rounded-lg px-3 py-2 bg-error-container/30 border border-error/40 text-on-surface">{problem}</p>}

      {cfg.kind === 'video' ? (
        <YouTubeBrowser m={m} onProblem={setProblem} />
      ) : results.length > 0 ? (
        <section aria-label="Results" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {results.map((it, i) => (
            <VideoCard key={`${it.id}-${i}`} it={it} n={i + 1} now={m.current?.id === it.id && m.index === i} onPlay={() => m.playIndex(i, results)} />
          ))}
        </section>
      ) : (
        <section className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-lg flex flex-col gap-3">
          <h2 className="text-base text-on-surface font-semibold">Search, or ask CARA</h2>
          <p className="text-sm text-on-surface-variant">Results appear here, numbered, so you can say “play the second one”. Try saying:</p>
          <ul className="flex flex-wrap gap-2">
            {cfg.say.map((x) => (
              <li key={x} className="px-3 py-1.5 rounded-full bg-surface-container text-xs text-on-surface">“{x}”</li>
            ))}
          </ul>
          <p className="text-[11px] text-on-surface-variant">While music or a video plays, start with “CARA, …” so CARA knows you are talking to it.</p>
        </section>
      )}
    </div>
  );
}
