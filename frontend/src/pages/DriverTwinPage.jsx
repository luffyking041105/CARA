import { useState } from 'react';
import { driverStatesData } from '../data/driverStates';
import { useDriverState } from '../context/DriverStateContext';
import { useLiveTwin } from '../context/LiveTwinContext';
import { liveDecision, liveDriver, liveInference } from '../utils/liveAdapters';
import MetricCard from '../components/dashboard/MetricCard';
import DriverHeader from '../components/digital-twin/DriverHeader';
import DriverStateSelector from '../components/digital-twin/DriverStateSelector';
import DriverInferenceCard from '../components/digital-twin/DriverInferenceCard';
import DriverHologram from '../components/digital-twin/DriverHologram';
import WellnessTrendChart from '../components/digital-twin/WellnessTrendChart';
import ComfortInterventions from '../components/digital-twin/ComfortInterventions';
import StatusTag from '../components/common/StatusTag';
import LiveSourceBar from '../components/common/LiveSourceBar';
import ModelExplanation from '../components/common/ModelExplanation';

const num = (x, digits = 1) => (typeof x === 'number' && Number.isFinite(x) ? x.toFixed(digits) : '–');

// The three metric cards in backend mode: only what the wellness model actually received.
function liveMetricCards(d) {
  return [
    {
      focusId: 'driver.behaviour',
      icon: 'route',
      iconClass: 'text-primary-container',
      label: 'Driving Behaviour (recorded trip)',
      chip: 'Model input',
      value: num(d.harshBrakes),
      unit: 'harsh brakes / 100 km',
      rows: [
        { label: 'Harsh accelerations / 100 km', value: num(d.harshAccels), valueClass: 'text-primary font-semibold' },
        { label: 'Speed variability (std)', value: d.speedStd != null ? `${num(d.speedStd)} km/h` : '–', valueClass: 'text-on-surface font-medium' },
      ],
    },
    {
      focusId: 'driver.heart',
      icon: 'ecg_heart',
      iconClass: 'text-error',
      label: 'Heart Rate',
      chip: d.heartRateMeasured ? 'Given' : 'Not measured',
      value: d.heartRateMeasured ? num(d.heartRate, 0) : '–',
      unit: d.heartRateMeasured ? 'BPM (given)' : 'no sensor connected',
      rows: [
        { label: 'Stops per km', value: num(d.stopsPerKm, 2), valueClass: 'text-primary font-semibold' },
        { label: 'Physiological stress model (M12)', value: d.physiologicalStress ? 'used' : 'not used', valueClass: 'text-on-surface font-medium' },
      ],
    },
    {
      focusId: 'driver.wellness',
      icon: 'bedtime',
      iconClass: 'text-primary',
      label: 'Fatigue (self-reported)',
      chip: d.tired ? 'Rules: tired' : 'Rules: not tired',
      value: d.reportedFatigue != null ? num(d.reportedFatigue, 0) : '–',
      unit: '/ 100',
      rows: [
        { label: 'Sleep last night', value: d.sleepHours != null ? `${num(d.sleepHours)} h` : 'not given', valueClass: 'text-primary font-semibold' },
        { label: 'Driving without a break', value: d.continuousMin != null ? `${num(d.continuousMin, 0)} min${d.hour ? ` • at ${d.hour}` : ''}` : '–', valueClass: 'text-tertiary font-medium' },
      ],
    },
  ];
}

export default function DriverTwinPage() {
  // The selected state lives in the shared context so the top bar, Overview and this page stay in sync.
  const { driverState, setDriverState } = useDriverState();
  const { live, loading, reportMood } = useLiveTwin();
  const [auditFeedback, setAuditFeedback] = useState(null);

  const driver = live ? liveDriver(live) : null;
  const selectedKey = (driver?.mood ?? driverState).toLowerCase();
  const data = driverStatesData[selectedKey] ?? driverStatesData.normal;

  const handleStateChange = (key) => {
    const mood = key.charAt(0).toUpperCase() + key.slice(1);
    if (live) reportMood(mood); // backend re-assesses the same scenario with the reported mood
    else setDriverState(mood);
  };

  const triggerAudit = () => {
    setAuditFeedback('Simulated response only. No sensors or cockpit actuators are connected.');
    setTimeout(() => setAuditFeedback(null), 3000);
  };

  const cards = driver
    ? liveMetricCards(driver)
    : [
        {
          icon: 'psychology', iconClass: 'text-primary-container', label: 'Cognitive State', chip: data.cognitiveChip, value: data.attentive, unit: 'Focus',
          rows: [
            { label: 'Reaction Time (Simulated)', value: data.reactionTime, valueClass: 'text-primary font-semibold' },
            { label: 'Mental Workload', value: data.workload, valueClass: 'text-on-surface font-medium' },
          ],
        },
        {
          focusId: 'driver.heart', icon: 'ecg_heart', iconClass: 'text-error', label: 'Autonomic State', chip: data.stressChip, value: data.bpm, unit: 'BPM (Simulated)',
          rows: [
            { label: 'HRV (RMSSD)', value: data.hrv, valueClass: 'text-primary font-semibold' },
            { label: 'Stress Level Index', value: data.stress, valueClass: 'text-on-surface font-medium' },
          ],
        },
        {
          icon: 'bedtime', iconClass: 'text-primary', label: 'Eye Closure & Fatigue', chip: data.eyeChip, value: data.fatigue, unit: '%',
          rows: [
            { label: 'PERCLOS Eye-Closure', value: data.perclos, valueClass: 'text-primary font-semibold' },
            { label: 'Steering Variability', value: data.headpose, valueClass: 'text-tertiary font-medium' },
          ],
        },
      ];

  const liveFeedback = live
    ? (() => {
        const dec = liveDecision(live);
        const why = driver.reasons.length ? ` Driver signals: ${driver.reasons.join('; ')}.` : '';
        return `Backend decision: ${dec.priorityName}.${why}`;
      })()
    : null;

  return (
    <div className="flex flex-col w-full gap-space-lg">
      <LiveSourceBar backendNote="Mood is self-reported; driving behaviour comes from a recorded VED trip; the wellness class is the M11 model's output. The portrait is your profile photo (never analysed); the trend stays illustrative." />
      <DriverHeader live={!!live} model={driver?.model ?? null} />
      <DriverStateSelector selectedKey={selectedKey} onSelect={handleStateChange} live={!!live} busy={loading} />

      <div className="flex flex-wrap items-center gap-2 -mb-2">
        <h2 className="text-sm text-on-surface-variant uppercase tracking-wider font-semibold">Driver metrics</h2>
        {live ? (
          <StatusTag kind="backend">wellness-model inputs for this scenario</StatusTag>
        ) : (
          <StatusTag kind="illustrative">sample values for the selected state</StatusTag>
        )}
        {driver?.model?.disclaimer && <span className="text-xs text-on-surface-variant">{driver.model.disclaimer}</span>}
      </div>

      {/* Main Gauges & Hologram View */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-space-lg items-stretch">
        <div className="lg:col-span-6 min-[1400px]:col-span-3 flex flex-col gap-space-md">
          <DriverInferenceCard data={data} live={live ? liveInference(live) : null} />
          <MetricCard {...cards[0]} />
        </div>

        <DriverHologram data={data} live={!!live} />

        <div className="lg:col-span-6 min-[1400px]:col-span-3 flex flex-col gap-space-md">
          <MetricCard {...cards[1]} />
          <MetricCard {...cards[2]} />
        </div>
      </div>

      {driver?.model?.attribution && (
        <section className="p-space-lg rounded-2xl bg-surface-container-low border border-surface-container-high/60">
          <ModelExplanation attribution={driver.model.attribution} subject={`wellness class “${driver.model.cls}” (${driver.model.name})`} />
        </section>
      )}

      {/* Trend & Comfort Interventions */}
      <div className="grid grid-cols-1 min-[1400px]:grid-cols-12 gap-space-lg">
        <WellnessTrendChart data={data} feedback={auditFeedback || liveFeedback || data.feedback} />
        <ComfortInterventions onTest={triggerAudit} />
      </div>
    </div>
  );
}
