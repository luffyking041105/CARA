import StatusTag from '../common/StatusTag';

// `model` (optional): backend wellness-model summary { name, cls, p }.
export default function DriverHeader({ live = false, model = null }) {
  return (
    <div className="flex flex-col xl:flex-row xl:items-end justify-between gap-space-md pb-2">
      <div className="flex flex-col gap-1.5 max-w-3xl">
        <div className="flex flex-wrap items-center gap-space-sm mb-1">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-primary-container/20 text-primary-container text-xs tracking-widest uppercase font-semibold">
            <span className="w-1.5 h-1.5 rounded-full bg-primary-container animate-pulse"></span>
            {live ? 'BACKEND | WELLNESS MODEL M11' : 'SIMULATION MODE | SYNTHETIC DATA'}
          </span>
          {live ? <StatusTag kind="backend">Random Forest wellness model</StatusTag> : <StatusTag kind="illustrative">sample values</StatusTag>}
        </div>
        <h1 className="text-3xl font-semibold text-on-surface tracking-tight">Driver Digital Twin &amp; Human Factors</h1>
        <p className="text-on-surface-variant text-sm">
          {live
            ? 'Mood and fatigue are self-reported. Driving behaviour comes from a real recorded VED trip. The wellness model was trained on synthetic labels; it is not a medical or psychological diagnosis. No camera or biosensor is connected.'
            : 'Manual driver-state selection (browser simulation). No in-cabin camera or biosensor is connected, and every driver value shown is illustrative.'}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-space-sm self-start xl:self-auto bg-surface-container-low p-1.5 rounded-xl shadow-sm">
        <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-surface-container">
          <span className="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">smart_toy</span>
          <span className="text-xs text-on-surface whitespace-nowrap">{live ? 'Self-report + recorded trip' : 'Sample signals (illustrative)'}</span>
        </div>
        <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-surface-container">
          <span className="material-symbols-outlined text-[16px] text-tertiary" aria-hidden="true">analytics</span>
          <span className="text-xs text-on-surface whitespace-nowrap">
            {model ? `Model: ${model.cls}, P = ${model.p.toFixed(2)}` : live ? 'Model not used (reported only)' : 'Model confidence: N/A (no model)'}
          </span>
        </div>
      </div>
    </div>
  );
}
