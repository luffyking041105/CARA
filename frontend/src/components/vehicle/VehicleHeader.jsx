import KpiTile from '../dashboard/KpiTile';
import StatusTag from '../common/StatusTag';
import { vehicleKpis } from '../../data/vehicleData';

export default function VehicleHeader({ resyncing, onResync, kpis = vehicleKpis, live = false, busy = false }) {
  return (
    <section className="flex flex-col gap-4 mb-8 relative z-10">
      <div className="flex flex-col xl:flex-row xl:items-end justify-between gap-4">
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-primary text-xs tracking-widest uppercase font-semibold">
            <span className="inline-block w-2 h-2 rounded-full bg-primary animate-pulse" aria-hidden="true"></span>
            <span>{live ? 'BACKEND | TRAINED MODELS' : 'SIMULATION MODE | SYNTHETIC DATA'}</span>
            {live ? <StatusTag kind="backend">M01–M04 + LSTM forecast</StatusTag> : <StatusTag kind="illustrative">sample values</StatusTag>}
          </div>
          <h1 className="text-3xl text-on-surface tracking-tight font-medium">Vehicle Digital Twin &amp; Diagnostics</h1>
          <p className="text-sm text-on-surface-variant max-w-3xl leading-relaxed">
            {live
              ? 'Component health predicted by the trained models from public records: a NASA battery cell (real lab data), a NASA C-MAPSS engine (turbofan simulation, a proxy for a car engine) and synthetic brake and tyre wear on real VED driving. No CAN bus or live telemetry is connected.'
              : 'Illustrative sample values for the vehicle twin (browser simulation). Switch to the backend scenario above to see the trained models’ outputs. No CAN bus or vehicle telemetry is connected.'}
          </p>
        </div>
        <div className="flex items-center gap-3 self-start xl:self-auto">
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-surface-container-low border border-surface-container-high">
            <span className={`h-2 w-2 rounded-full ${live ? 'bg-tertiary' : 'bg-outline'}`} aria-hidden="true"></span>
            <span className="text-xs text-on-surface">{live ? 'Model outputs • random test scenario' : 'Sample view • no fault or diagnostic data connected'}</span>
          </div>
          <button
            onClick={onResync}
            disabled={busy}
            className="flex items-center gap-2 px-4 py-2 bg-primary-container text-on-primary-container rounded-xl text-xs font-semibold hover:brightness-110 transition-all shadow-md disabled:opacity-50"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">sync</span>
            <span>{live ? (busy ? 'Assessing…' : 'New Scenario') : resyncing ? 'Resync (simulated)…' : 'Simulate Resync'}</span>
          </button>
        </div>
      </div>

      <div data-cara-focus="vehicle.overall" className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {kpis.map((kpi) => (
          <KpiTile key={kpi.label} {...kpi} />
        ))}
      </div>
    </section>
  );
}
