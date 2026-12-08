import { useState } from 'react';
import VehicleHero from '../components/overview/VehicleHero';
import VehicleTwinCard from '../components/overview/VehicleTwinCard';
import DriverTwinCard from '../components/overview/DriverTwinCard';
import EnvironmentTwinCard from '../components/overview/EnvironmentTwinCard';
import DecisionSynthesisCard from '../components/overview/DecisionSynthesisCard';
import LiveSourceBar from '../components/common/LiveSourceBar';
import StartScenarioButton from '../components/assistant/StartScenarioButton';
import { useCaraVoice } from '../context/CaraVoiceContext';
import { useDriverState } from '../context/DriverStateContext';
import { useEnvironmentState } from '../context/EnvironmentStateContext';
import { useLiveTwin } from '../context/LiveTwinContext';
import { BASELINE_COMPONENTS } from '../data/vehicleHealth';
import { evaluateDecision } from '../utils/decisionRules';
import { liveComponents, liveDecision, liveDriver, livePreset } from '../utils/liveAdapters';

export default function Overview() {
  // Driver state and environment scenario are shared with the Driver Twin / Environment Twin screens and the top bar.
  const { driverState, setDriverState } = useDriverState();
  const { preset: samplePreset } = useEnvironmentState();
  const { live, loading, reportMood, online } = useLiveTwin();
  const voice = useCaraVoice();
  const [advisorySent, setAdvisorySent] = useState(false);

  // Backend scenario when connected; otherwise the same Table II simulation as the Decision Engine screen.
  const components = live ? liveComponents(live) : BASELINE_COMPONENTS;
  const preset = live ? livePreset(live) : samplePreset;
  const driver = live ? liveDriver(live) : null;
  const mood = driver?.mood ?? driverState;
  const decision = live ? liveDecision(live) : evaluateDecision({ components, driverState, ers: preset.ersExact });

  const handleSimulateAlert = () => {
    setAdvisorySent(true);
    setTimeout(() => setAdvisorySent(false), 3000);
  };

  return (
    <div className="flex flex-col w-full gap-space-xl max-w-7xl mx-auto pb-12">
      <LiveSourceBar backendNote="VHS, component health, wellness class, ERS and the recommendation below come from the backend for this scenario." />
      <VehicleHero
        live={live ? { vhs: decision.vhs, ers: decision.ersDisplay, priority: decision.priority, recommendation: decision.priorityName, seed: live.scenario?.seed } : null}
        action={
          /* START: CARA welcomes the driver, assesses a NEW random scenario (shown on every screen) and talks about it */
          <StartScenarioButton compact started={voice.active} busy={loading} disabled={!online} onPress={voice.start} />
        }
      />

      {/* 3 Digital Twin Summary Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 min-[1400px]:grid-cols-3 gap-space-lg">
        <VehicleTwinCard components={live ? components : null} vhs={live ? decision.vhs : null} live={!!live} />
        <DriverTwinCard driverState={mood} setDriverState={live ? reportMood : setDriverState} live={driver} busy={loading} />
        <EnvironmentTwinCard preset={preset} />
      </div>

      <DecisionSynthesisCard
        decision={decision}
        inputs={{ components, driverState: mood, preset }}
        advisorySent={advisorySent}
        onSimulateAlert={handleSimulateAlert}
      />
    </div>
  );
}
