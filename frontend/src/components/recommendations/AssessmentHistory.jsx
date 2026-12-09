import { BADGE_CLASS } from '../../utils/decisionRules';

// Stored assessments (GET /assessments). The browser reads them through the CARA API; it never holds a database key.
export default function AssessmentHistory({ rows, state, error, onOpen, onRefresh, selectedId }) {
  return (
    <section className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-lg flex flex-col gap-space-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-base text-on-surface font-semibold">My recommendation history</h2>
        <button
          type="button"
          onClick={onRefresh}
          className="px-3 py-1.5 rounded-lg bg-surface-container-high text-on-surface text-xs font-semibold flex items-center gap-1 hover:bg-surface-bright"
        >
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">refresh</span>
          Refresh
        </button>
      </div>
      <p className="text-[11px] text-on-surface-variant">
        Your assessments saved to your account (Supabase, through the backend), newest first. Rows marked “demo” were computed on public demonstration records.
      </p>
      {state === 'loading' && <p className="text-xs text-on-surface-variant">Loading…</p>}
      {state === 'error' && <p className="text-xs text-error">{error}</p>}
      {state === 'done' && rows.length === 0 && <p className="text-xs text-on-surface-variant">No stored assessments yet.</p>}
      {rows.length > 0 && (
        <ul className="flex flex-col gap-1.5">
          {rows.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                onClick={() => onOpen(r.id)}
                aria-current={selectedId === r.id ? 'true' : undefined}
                className={`w-full text-left rounded-xl px-3 py-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs border transition-colors ${
                  selectedId === r.id ? 'border-primary bg-surface-container' : 'border-transparent hover:bg-surface-container'
                }`}
              >
                <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${BADGE_CLASS[r.priority]}`}>
                  P{r.priority} {r.recommendation}
                </span>
                <span className="text-on-surface font-mono">VHS {r.vhs} • ERS {r.ers}</span>
                <span className="text-on-surface-variant">mood {r.reported_mood}{r.wellness_class ? `, model ${r.wellness_class}` : ''}</span>
                <span className="text-on-surface-variant">{r.is_demo ? 'demo' : 'user input'}</span>
                <span className="ml-auto text-on-surface-variant font-mono">{new Date(r.created_at).toLocaleString()}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
