import { useEffect, useRef, useState } from 'react';
import { subsystems } from '../data/vehicleData';
import VehicleHeader from '../components/vehicle/VehicleHeader';
import SpatialTwinCockpit from '../components/vehicle/SpatialTwinCockpit';
import SubsystemHealthCard from '../components/vehicle/SubsystemHealthCard';
import HealthTrendChart from '../components/vehicle/HealthTrendChart';
import DiagnosticStatus from '../components/vehicle/DiagnosticStatus';
import VehicleFooter from '../components/vehicle/VehicleFooter';
import StatusTag from '../components/common/StatusTag';
import LiveSourceBar from '../components/common/LiveSourceBar';
import ModelExplanation from '../components/common/ModelExplanation';
import { useLiveTwin } from '../context/LiveTwinContext';
import { useCaraVoice } from '../context/CaraVoiceContext';

const HOTSPOT_FOR = {
  'vehicle.battery': 'hotspotBattery', 'vehicle.engine': 'hotspotPowertrain',
  'vehicle.brakes': 'hotspotBrakes', 'vehicle.tires': 'hotspotChassis',
};
import { liveDiagnostics, liveHotspots, liveSubsystems, liveVehicleKpis } from '../utils/liveAdapters';

const COMPONENT_NAME = { battery: 'Battery', engine: 'Engine', brakes: 'Brakes', tires: 'Tyres' };

// One "why" panel with a tab per model-based component (backend mode only).
function VehicleExplanations({ snapshot, focusTarget }) {
  const keys = Object.keys(COMPONENT_NAME).filter((k) => snapshot.vehicle.components[k]?.attribution);
  const [tab, setTab] = useState(keys[0]);
  useEffect(() => {
    const k = focusTarget?.startsWith('vehicle.') && focusTarget.slice(8);
    if (k && keys.includes(k)) setTab(k);
  }, [focusTarget]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!keys.length) return null;
  const current = keys.includes(tab) ? tab : keys[0];
  const c = snapshot.vehicle.components[current];
  return (
    <section className="mb-8 p-space-lg rounded-2xl bg-surface-container-low border border-surface-container-high/60 flex flex-col gap-4">
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Component">
        {keys.map((k) => (
          <button
            key={k}
            role="tab"
            aria-selected={k === current}
            onClick={() => setTab(k)}
            className={`px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors ${
              k === current ? 'bg-primary/15 text-primary border-primary/40' : 'text-on-surface-variant border-outline-variant hover:text-on-surface'
            }`}
          >
            {COMPONENT_NAME[k]}
          </button>
        ))}
      </div>
      <ModelExplanation attribution={c.attribution} subject={`${COMPONENT_NAME[current]} (${c.model})`} />
    </section>
  );
}

export default function VehicleTwinPage() {
  const { live, loading, newScenario } = useLiveTwin();
  const { focus } = useCaraVoice();
  const [selectedHotspot, setSelectedHotspot] = useState(null);

  // When CARA talks about a component, its hotspot on the car opens too.
  useEffect(() => {
    const id = focus && HOTSPOT_FOR[focus.target];
    if (id) setSelectedHotspot({ id });
  }, [focus]);
  // Two independent actions, each with its own state:
  const [resyncing, setResyncing] = useState(false); // "Force Resync" button
  const [diagnosticRunning, setDiagnosticRunning] = useState(false); // "Run Diagnostic" button
  const [diagComplete, setDiagComplete] = useState(false);
  const timers = useRef([]);

  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  const later = (fn, ms) => timers.current.push(setTimeout(fn, ms));

  // Simulation mode only (no backend call). In backend mode these buttons load a new random scenario instead.
  const runResync = () => {
    setResyncing(true);
    later(() => setResyncing(false), 1500);
  };

  const runDiagnostic = () => {
    setDiagnosticRunning(true);
    setDiagComplete(false);
    later(() => {
      setDiagnosticRunning(false);
      setDiagComplete(true);
    }, 1500);
  };

  return (
    <div className="flex flex-col w-full">
      <div className="relative w-full overflow-hidden">
        <div className="absolute -top-40 left-1/3 w-[600px] h-[350px] bg-primary-container/10 rounded-full blur-[140px] pointer-events-none"></div>
        <div className="absolute top-96 right-0 w-[500px] h-[300px] bg-secondary-container/15 rounded-full blur-[120px] pointer-events-none"></div>

        <div className="relative z-10 mb-6">
          <LiveSourceBar backendNote="Health, VHS, forecasts and errors below are trained-model outputs on the scenario's records. The 30-day trend shows your stored assessments." />
        </div>
        <VehicleHeader
          resyncing={resyncing}
          onResync={live ? newScenario : runResync}
          kpis={live ? liveVehicleKpis(live) : undefined}
          live={!!live}
          busy={loading}
        />
        <SpatialTwinCockpit selectedHotspot={selectedHotspot} onSelect={setSelectedHotspot} hotspots={live ? liveHotspots(live) : undefined} />

        {/* Subsystem Health Cards */}
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <h2 className="text-sm text-on-surface-variant uppercase tracking-wider font-semibold">Subsystem health</h2>
          {live ? (
            <StatusTag kind="backend">trained models; reference value = true value in the record</StatusTag>
          ) : (
            <StatusTag kind="illustrative">sample values, VHS computed from them</StatusTag>
          )}
        </div>
        <section className="grid grid-cols-1 md:grid-cols-2 min-[1400px]:grid-cols-4 gap-6 mb-8">
          {(live ? liveSubsystems(live) : subsystems).map((s) => (
            <SubsystemHealthCard key={s.id} {...s} />
          ))}
        </section>

        {live && <VehicleExplanations snapshot={live} focusTarget={focus?.target} />}

        {/* Trend svg and Diagnostic status */}
        <section className="grid grid-cols-1 xl:grid-cols-12 gap-6 mb-8">
          <HealthTrendChart />
          <DiagnosticStatus
            running={live ? loading : diagnosticRunning}
            complete={diagComplete}
            onRun={live ? newScenario : runDiagnostic}
            live={live ? liveDiagnostics(live) : null}
          />
        </section>

        <VehicleFooter live={!!live} />
      </div>
    </div>
  );
}
