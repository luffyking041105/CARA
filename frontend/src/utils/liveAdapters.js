// Adapters: turn a CARA API snapshot (GET /demo/random, /demo/snapshot, /assess) into the props the existing screen
// components already use, so backend results appear in the same design.
//
// Rules followed here:
//   - Only values the backend actually computed are shown as backend values (model outputs, VHS, ERS and its inputs,
//     the driver model and its inputs, the Table II decision).
//   - Nothing is invented. Where the backend has no such value (for example heart rate when none was given), the
//     text says "not measured". Decorative sample values that remain on screen keep their "Illustrative" labels.

import { COMPONENT_LABELS } from '../data/vehicleHealth';
import { weatherPresets, ersStatus } from '../data/environmentPresets';
import { BADGE_CLASS, PRIORITY_CLASS, PRIORITY_NAMES, RULE_TEXT } from './decisionRules';
import { round1 } from './numeric';

const f1 = (x) => (typeof x === 'number' && Number.isFinite(x) ? round1(x).toFixed(1) : '–');
const pct = (p) => `${Math.round(p * 100)}%`;

// ---------------------------------------------------------------- decision
const LIVE_CONTENT = {
  1: ['Emergency Alert', 'The backend decision engine matched the Emergency Alert rule from the model outputs and the reported driver state. CARA is advisory only.'],
  2: ['Take Rest', 'The backend decision engine matched the Take Rest rule (driver tired, from the self-report or the wellness model).'],
  3: ['Slow Down', 'The backend decision engine matched the Slow Down rule (ERS at or above 60, or driver agitated).'],
  4: ['Vehicle Service', 'The backend decision engine matched the Vehicle Service rule (VHS below 60, or a component below 40), using the trained models’ health estimates.'],
  5: ['Safe Driving: no rule matched', 'None of the Table II conditions matched for this scenario, so the backend recommends Safe Driving.'],
};

// Same shape as utils/decisionRules.evaluateDecision(), filled from the backend decision.
export function liveDecision(snapshot) {
  const d = snapshot.decision;
  const p = d.priority;
  return {
    live: true,
    vhs: round1(snapshot.vehicle.vhs_exact ?? snapshot.vehicle.vhs),
    vhsExact: snapshot.vehicle.vhs_exact,
    ersDisplay: round1(snapshot.environment.ers_exact ?? snapshot.environment.ers),
    priority: p,
    priorityName: PRIORITY_NAMES[p],
    priorityText: `PRIORITY ${p} : ${PRIORITY_NAMES[p].toUpperCase()}`,
    priorityClass: PRIORITY_CLASS[p],
    badgeClass: BADGE_CLASS[p],
    ruleText: d.rule ?? RULE_TEXT[p],
    because: d.because,
    titleText: LIVE_CONTENT[p][0],
    descText: LIVE_CONTENT[p][1],
  };
}

// ---------------------------------------------------------------- vehicle
export const liveComponents = (snapshot) =>
  Object.fromEntries(Object.entries(snapshot.vehicle.health).map(([k, v]) => [k, round1(v)]));

function reference(snapshot, key) {
  const demo = snapshot.demo;
  if (!demo) return null;
  return { battery: demo.battery?.true_soh_pct, engine: demo.engine?.true_health_pct,
    brakes: demo.brakes_and_tires?.true_brake_health_pct, tires: demo.brakes_and_tires?.true_tyre_health_pct }[key];
}

const CARD_META = {
  battery: { id: 'battery', icon: 'battery_charging_full', iconBox: 'bg-primary-container/15 text-primary', title: 'Battery Health' },
  engine: { id: 'powertrain', icon: 'electric_bolt', iconBox: 'bg-primary-container/15 text-primary', title: 'Engine / Powertrain Health' },
  brakes: { id: 'brakes', icon: 'disc_full', iconBox: 'bg-secondary-container/20 text-secondary', title: 'Brake Health' },
  tires: { id: 'chassis', icon: 'tune', iconBox: 'bg-tertiary-container/20 text-on-tertiary-container', title: 'Tires & Chassis Health' },
};

// Props for components/vehicle/SubsystemHealthCard, one per component, from the trained models' outputs.
export function liveSubsystems(snapshot) {
  return ['battery', 'engine', 'brakes', 'tires'].map((k) => {
    const c = snapshot.vehicle.components[k];
    const ref = reference(snapshot, k);
    const metrics = [];
    if (k === 'engine' && c.rul_cycles_capped != null) {
      metrics.push({ label: 'Predicted RUL', value: f1(c.rul_cycles_capped), unit: 'cycles (cap 125)', size: 'base', valueClass: 'text-on-surface' });
    } else {
      metrics.push({ label: 'Predicted health', value: f1(c.health), unit: k === 'battery' ? '% SOH' : '/ 100', size: 'base', valueClass: 'text-on-surface' });
    }
    metrics.push({
      label: 'Expected error',
      value: c.expected_error != null ? `± ${f1(c.expected_error)}` : '–',
      size: 'sm',
      valueClass: c.confidence === 'lower' ? 'text-secondary' : 'text-primary',
    });
    if (k === 'battery' && c.forecast) {
      metrics.push({ label: 'Next check (LSTM)', value: `${f1(c.forecast.next_check_soh_pct)}%`, size: 'sm', valueClass: 'text-tertiary' });
    } else {
      metrics.push({ label: 'Confidence', value: c.confidence === 'lower' ? 'Lower (EV)' : c.confidence ?? '–', size: 'sm', valueClass: c.confidence === 'lower' ? 'text-secondary' : 'text-tertiary' });
    }
    metrics.push({ label: 'Model', value: c.model ?? c.source, size: 'sm', valueClass: 'text-on-surface-variant font-mono text-[11px]' });
    return {
      ...CARD_META[k],
      subtitle: c.data_label ?? c.source,
      soh: `${f1(c.health)}%`,
      metrics,
      footer: { label: 'Reference value in the record', value: ref != null ? `${f1(ref)}%` : 'not available', valueClass: 'text-tertiary' },
    };
  });
}

// Props for components/dashboard/KpiTile on the Vehicle Twin header.
export function liveVehicleKpis(snapshot) {
  const h = snapshot.vehicle.health;
  const [lowKey, lowVal] = Object.entries(h).sort((a, b) => a[1] - b[1])[0];
  const fc = snapshot.vehicle.components.battery?.forecast;
  const d = snapshot.decision;
  return [
    { label: 'Vehicle Health Score (VHS)', value: `${f1(snapshot.vehicle.vhs)}%`, valueClass: snapshot.vehicle.vhs < 60 ? 'text-error' : 'text-tertiary', unit: 'Eq. 1 on model outputs', unitClass: 'text-on-surface-variant' },
    { label: 'Lowest component', value: f1(lowVal), valueClass: lowVal < 40 ? 'text-error' : 'text-on-surface', unit: COMPONENT_LABELS[lowKey], unitClass: 'text-on-surface-variant' },
    { label: 'Battery next check', value: fc ? `${f1(fc.next_check_soh_pct)}%` : '–', valueClass: 'text-primary', unit: fc ? 'SOH forecast (LSTM)' : 'no history given', unitClass: 'text-primary-fixed-dim' },
    { label: 'Recommendation', value: `P${d.priority}`, valueClass: d.priority <= 3 ? 'text-error' : 'text-tertiary', unit: d.recommendation, unitClass: 'text-on-surface-variant' },
  ];
}

const HOTSPOT_COORDS = {
  battery: { id: 'hotspotBattery', label: 'Battery Pack Tray', coords: 'top-[52%] left-[48%]' },
  brakes: { id: 'hotspotBrakes', label: 'Brakes: Friction & Regen', coords: 'top-[64%] left-[28%]' },
  engine: { id: 'hotspotPowertrain', label: 'Engine / Powertrain', coords: 'top-[48%] left-[78%]' },
  tires: { id: 'hotspotChassis', label: 'Tires & Chassis', coords: 'top-[45%] left-[8%] sm:left-[max(8%,6.5rem)]' },
};

export function liveHotspots(snapshot) {
  return Object.entries(HOTSPOT_COORDS).map(([k, h]) => {
    const c = snapshot.vehicle.components[k];
    return { ...h, status: `${f1(c.health)}% health • ${c.model ?? c.source} • ± ${f1(c.expected_error)}` };
  });
}

export function liveDiagnostics(snapshot) {
  const comps = Object.values(snapshot.vehicle.components);
  return {
    modelsUsed: `${comps.filter((c) => c.source === 'model').length} / ${comps.length}`,
    lowerConfidence: comps.filter((c) => c.confidence === 'lower').length,
    below40: comps.filter((c) => c.health < 40).length,
  };
}

// ---------------------------------------------------------------- driver
const CLASS_LABEL = { normal: 'Normal', fatigued: 'Fatigued', stressed_agitated: 'Stressed / agitated', high_risk: 'High risk' };

function hourFrom(sin, cos) {
  if (sin == null || cos == null) return null;
  const h = ((Math.atan2(sin, cos) / (2 * Math.PI)) * 24 + 24) % 24;
  const hh = Math.floor(h);
  const mm = Math.round((h - hh) * 60);
  return `${String(hh).padStart(2, '0')}:${String(mm === 60 ? 0 : mm).padStart(2, '0')}`;
}

// Everything the Driver Twin screen shows from the backend. `null` fields mean "not available in this assessment".
export function liveDriver(snapshot) {
  const dr = snapshot.driver;
  const wm = dr.wellness_model;
  const x = wm?.inputs ?? {};
  const p = wm ? wm.probabilities[wm.wellness_class] : null;
  return {
    mood: dr.reported_mood,
    tired: dr.tired,
    agitated: dr.agitated,
    reasons: [...(dr.reasons?.tired ?? []), ...(dr.reasons?.agitated ?? [])],
    model: wm
      ? {
          name: wm.model,
          dataLabel: wm.data_label,
          cls: CLASS_LABEL[wm.wellness_class] ?? wm.wellness_class,
          p,
          probabilities: wm.probabilities,
          alert: wm.alert,
          disclaimer: wm.disclaimer,
          attribution: wm.attribution ?? null,
        }
      : null,
    // the wellness model's inputs (self-reports + behaviour computed from the recorded trip)
    reportedFatigue: x.reported_fatigue ?? null,
    sleepHours: x.sleep_provided ? x.sleep_hours : null,
    continuousMin: x.continuous_driving_min ?? null,
    hour: hourFrom(x.hour_sin, x.hour_cos),
    harshBrakes: x.harsh_brakes_per_100km ?? null,
    harshAccels: x.harsh_accels_per_100km ?? null,
    speedStd: x.speed_std_kmh ?? null,
    stopsPerKm: x.stops_per_km ?? null,
    heartRateMeasured: !!x.hr_provided,
    heartRate: x.hr_provided ? x.heart_rate_bpm : null,
    physiologicalStress: dr.physiological_stress,
    tripNote: (dr.notes ?? []).find((n) => n.includes('trip')) ?? null,
  };
}

// Props for components/digital-twin/DriverInferenceCard in backend mode.
export function liveInference(snapshot) {
  const d = liveDriver(snapshot);
  if (!d.model) return null;
  const score = Math.round(d.model.p * 100);
  return { score, dashoffset: Math.round(264 * (1 - score / 100)), desc: d.model.cls, confidence: `P = ${d.model.p.toFixed(2)} (wellness model)` };
}

// ---------------------------------------------------------------- environment
// Nearest illustrative preset for the decorative values (temperature, friction ...) that the backend does not have.
const DECOR_FOR = { Clear: 'clear', Rain: 'drizzle', Storm: 'rain', Fog: 'fog' };

// Same shape as data/environmentPresets weatherPresets[key]: ERS, its inputs and contributions from the backend;
// decorative fields borrowed from the nearest illustrative preset (their cards keep the "Illustrative" label).
export function livePreset(snapshot) {
  const e = snapshot.environment;
  const decor = weatherPresets[DECOR_FOR[e.inputs.weather] ?? 'drizzle'];
  const ersExact = e.ers_exact ?? e.ers;
  const ers = round1(ersExact);
  const status = ersStatus(ersExact);
  return {
    ...decor,
    live: true,
    key: 'live',
    summary: `${e.inputs.weather}, ${e.inputs.road} road`,
    inputs: { weatherCategory: e.inputs.weather, roadCategory: e.inputs.road, density: e.inputs.traffic_density, visibilityKm: e.inputs.visibility_km },
    scores: e.scores,
    contributions: e.contributions,
    ers,
    ersExact,
    ersStatus: status.short,
    ersStatusLong: status.long.replace(' (simulated)', ''),
    hudBarWidth: `${ers}%`,
    ersOffset: round1(301.6 - (ers / 100) * 226.2),
    trafficDensity: Number(e.inputs.traffic_density).toFixed(2),
    visibility: String(e.inputs.visibility_km),
    source: e.source,
    method: e.method,
    decorFrom: decor.summary,
  };
}

export const probabilityText = (probs) =>
  Object.entries(probs)
    .sort((a, b) => b[1] - a[1])
    .map(([k, v]) => `${CLASS_LABEL[k] ?? k} ${pct(v)}`)
    .join(' • ');
