import { useEffect, useState } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';
import { useMedia } from '../context/MediaContext';
import StatusTag from '../components/common/StatusTag';

// Apps: YouTube (videos) and Music (YouTube's Music category). Search by typing or by voice ("CARA, play ..."),
// paste a YouTube link, then pick a result. The player stays at the bottom of every screen while it plays.
const APPS = {
  youtube: { label: 'YouTube', icon: 'smart_display', kind: 'video', placeholder: 'Search YouTube, or paste a YouTube link', say: ['Search YouTube for cricket highlights', 'Play the second one', 'Make the video bigger'] },
  music: { label: 'Music', icon: 'library_music', kind: 'music', placeholder: 'Search a song, artist or album', say: ['Play Shape of You', 'Play songs by A. R. Rahman', 'Next song', 'Volume up'] },
};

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
          <StatusTag kind="backend">YouTube Data API search; YouTube's own player</StatusTag>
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

      {results.length > 0 ? (
        <section aria-label="Results" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {results.map((it, i) => {
            const now = m.current?.id === it.id && m.index === i;
            return (
              <button
                key={`${it.id}-${i}`}
                type="button"
                onClick={() => m.playIndex(i, results)}
                className={`text-left rounded-xl overflow-hidden bg-surface-container-low border transition hover:border-primary/60 ${now ? 'border-primary ring-2 ring-primary/40' : 'border-surface-container-high'}`}
              >
                <div className="relative aspect-video bg-black">
                  {it.thumbnail && <img src={it.thumbnail} alt="" loading="lazy" className="w-full h-full object-cover" />}
                  <span className="absolute top-2 left-2 px-2 py-0.5 rounded-md bg-black/70 text-white text-[11px] font-mono">{i + 1}</span>
                  {now && <span className="absolute bottom-2 right-2 px-2 py-0.5 rounded-md bg-primary-container text-on-primary-container text-[11px] font-semibold">Now playing</span>}
                </div>
                <div className="p-3 flex flex-col gap-0.5">
                  <span className="text-sm text-on-surface font-medium line-clamp-2">{it.title || 'YouTube video'}</span>
                  <span className="text-xs text-on-surface-variant truncate">{it.channel}</span>
                </div>
              </button>
            );
          })}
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
