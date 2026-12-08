import { useEnvironmentState } from '../context/EnvironmentStateContext';
import { useLiveTwin } from '../context/LiveTwinContext';
import { liveDecision, livePreset } from '../utils/liveAdapters';
import EnvironmentBanner from '../components/environment/EnvironmentBanner';
import SpatialMapSection from '../components/environment/SpatialMapSection';
import ErsGaugeCard from '../components/environment/ErsGaugeCard';
import AtmosphericCard from '../components/environment/AtmosphericCard';
import SurfaceGripCard from '../components/environment/SurfaceGripCard';
import TrafficOpticalCard from '../components/environment/TrafficOpticalCard';
import DecisionInfluenceSection from '../components/environment/DecisionInfluenceSection';
import LiveSourceBar from '../components/common/LiveSourceBar';

export default function EnvironmentTwinPage() {
  // The selected scenario is shared with the Overview (see EnvironmentStateContext), so the two never disagree.
  const { presetKey, setPresetKey, preset } = useEnvironmentState();
  const { live, setMode } = useLiveTwin();
  const current = live ? livePreset(live) : preset;

  // Picking a sample preset while a backend scenario is shown switches the screen to the browser simulation.
  const selectPreset = (key) => {
    setPresetKey(key);
    if (live) setMode('simulation');
  };

  return (
    <div className="flex flex-col w-full gap-space-lg">
      <LiveSourceBar backendNote="Weather, road, traffic and visibility are the scenario's simulated inputs; the ERS and its contributions are computed by the backend. Detail cards stay illustrative." />
      <EnvironmentBanner presetKey={presetKey} onSelect={selectPreset} live={live ? current : null} />
      <SpatialMapSection current={current} />

      {/* 4 Bento Cards */}
      <section className="grid grid-cols-1 md:grid-cols-2 min-[1400px]:grid-cols-4 gap-space-md">
        <ErsGaugeCard current={current} />
        <AtmosphericCard current={current} />
        <SurfaceGripCard current={current} />
        <TrafficOpticalCard current={current} />
      </section>

      <DecisionInfluenceSection current={current} decision={live ? liveDecision(live) : null} />
    </div>
  );
}
