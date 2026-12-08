import { BADGE_CLASS } from '../../utils/decisionRules';
import { COMPONENT_LABELS } from '../../data/vehicleHealth';
import StatusTag from '../common/StatusTag';
import AssessmentResult from '../recommendations/AssessmentResult';

const fmt = (x) => (typeof x === 'number' ? x.toFixed(1) : '–');

// What the models predicted for the current random scenario, so the audience can see what CARA is talking about.
export default function ScenarioPanel({ snapshot }) {
  if (!snapshot) {
    return (
      <section className="rounded-2xl border border-dashed border-surface-container-highest p-space-lg text-sm text-on-surface-variant">
        No scenario yet. Press <strong className="text-on-surface">START</strong>: CARA will welcome you, generate a random test
        scenario, run the models and talk you through the result.
      </section>
    );
  }
  const { decision, vehicle, driver, environment, scenario } = snapshot;
  return (
    <section className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-md flex flex-col gap-space-sm" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className={`px-3 py-1.5 rounded-full text-xs font-bold tracking-wider uppercase ${BADGE_CLASS[decision.priority]}`}>
          P{decision.priority}: {decision.recommendation}
        </span>
        <StatusTag kind="backend" />
      </div>
      <p className="font-mono text-xs text-on-surface">
        <span className="text-primary font-semibold">Because:</span> {decision.because}
      </p>

      <div className="grid grid-cols-2 gap-2 text-xs">
        {Object.entries(vehicle.health).map(([k, v]) => (
          <div key={k} className="rounded-lg bg-surface-container px-3 py-2 flex justify-between gap-2">
            <span className="text-on-surface-variant">{COMPONENT_LABELS[k]}</span>
            <span className="font-mono text-on-surface">{fmt(v)}</span>
          </div>
        ))}
        <div className="rounded-lg bg-surface-container px-3 py-2 flex justify-between gap-2">
          <span className="text-on-surface-variant">VHS</span>
          <span className="font-mono text-on-surface">{fmt(vehicle.vhs)}</span>
        </div>
        <div className="rounded-lg bg-surface-container px-3 py-2 flex justify-between gap-2">
          <span className="text-on-surface-variant">ERS</span>
          <span className="font-mono text-on-surface">{fmt(environment.ers)}</span>
        </div>
      </div>

      <div className="text-xs text-on-surface-variant flex flex-col gap-0.5">
        <span>
          Driver: reported <strong className="text-on-surface">{driver.reported_mood}</strong>
          {scenario?.mood_source ? ` (${scenario.mood_source})` : ''}
          {driver.wellness_model ? `; wellness model: ${driver.wellness_model.wellness_class}` : ''}
        </span>
        <span>
          Road: {environment.inputs.weather}, {environment.inputs.road}, traffic {environment.inputs.traffic_density}, visibility{' '}
          {environment.inputs.visibility_km} km
        </span>
      </div>

      {scenario && (
        <p className="text-[11px] text-on-surface-variant border-t border-surface-container-high/60 pt-2">
          <StatusTag kind="simulated" className="mr-1">random inputs</StatusTag>
          Seed <span className="font-mono text-on-surface">{scenario.seed}</span> (repeat it with{' '}
          <span className="font-mono">/demo/random?seed={scenario.seed}</span>). {scenario.label}
        </p>
      )}

      <details>
        <summary className="cursor-pointer text-xs text-primary hover:underline w-fit">All model outputs, data labels and reference values</summary>
        <div className="mt-2">
          <AssessmentResult snapshot={snapshot} />
        </div>
      </details>
    </section>
  );
}
