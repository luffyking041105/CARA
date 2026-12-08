import { useEffect, useState } from 'react';
import { getDemoOptions } from '../../api/caraApi';
import { DRIVER_STATE_OPTIONS } from '../../data/decisionEngine';

// Inputs of GET /demo/snapshot. Vehicle data comes from real public records chosen by ID (NASA engine and battery
// cell, a recorded VED trip) and the labelled synthetic wear set. Driver and environment values are typed here.
export const DEFAULT_DEMO_PARAMS = {
  engine_id: 'FD001_031',
  battery_cell: 'RW3',
  battery_check: 20,
  wear_vehicle: 10,
  wear_snapshot: 20,
  trip: 0,
  reported_mood: 'Normal',
  reported_fatigue: 30,
  hour_of_day: 14,
  continuous_driving_min: 45,
  sleep_hours: '',
  weather: 'Rain',
  road: 'Wet',
  traffic_density: 0.42,
  visibility_km: 7.5,
  driver_mode: 'reported+model',
};

const field = 'flex flex-col gap-1 text-xs text-on-surface-variant';
const input =
  'rounded-lg bg-surface-container border border-surface-container-highest px-2.5 py-1.5 text-sm text-on-surface focus:outline focus:outline-2 focus:outline-primary';

export default function LiveAssessmentForm({ params, setParams, explain, setExplain, store, setStore, onRun, running, disabled }) {
  const [options, setOptions] = useState(null);
  useEffect(() => {
    getDemoOptions().then(setOptions).catch(() => setOptions(null));
  }, []);

  const set = (k) => (e) => setParams((p) => ({ ...p, [k]: e.target.type === 'number' || e.target.type === 'range' ? (e.target.value === '' ? '' : Number(e.target.value)) : e.target.value }));

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onRun();
      }}
      className="rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-lg flex flex-col gap-space-md"
    >
      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm text-on-surface font-semibold mb-1">Vehicle records (real public data, chosen by ID)</legend>
        <div className="grid grid-cols-2 gap-space-sm">
          <label className={field}>
            Engine (NASA C-MAPSS, proxy)
            <input className={input} list="engine-ids" value={params.engine_id} onChange={set('engine_id')} required />
            <datalist id="engine-ids">
              {options?.engine_ids_example.map((id) => <option key={id} value={id} />)}
            </datalist>
          </label>
          <label className={field}>
            Battery cell (NASA)
            <select className={input} value={params.battery_cell} onChange={set('battery_cell')}>
              {(options?.battery_cells ?? ['RW3', 'RW4', 'RW5', 'RW6']).map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
          <label className={field}>
            Battery capacity check #
            <input className={input} type="number" min="3" value={params.battery_check} onChange={set('battery_check')} />
          </label>
          <label className={field}>
            Recorded VED trip
            <select className={input} value={params.trip} onChange={set('trip')}>
              {[0, 1, 2, 3].map((t) => <option key={t} value={t}>Trip {t}</option>)}
            </select>
          </label>
          <label className={field}>
            Wear vehicle (synthetic wear)
            <select className={input} value={params.wear_vehicle} onChange={set('wear_vehicle')}>
              {(options?.wear_vehicle_ids_example ?? [10]).map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          </label>
          <label className={field}>
            Wear snapshot #
            <input className={input} type="number" min="0" value={params.wear_snapshot} onChange={set('wear_snapshot')} />
          </label>
        </div>
      </fieldset>

      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm text-on-surface font-semibold mb-1">Driver (self-reported; no camera or emotion detection)</legend>
        <div className="grid grid-cols-2 gap-space-sm">
          <label className={field}>
            Reported mood
            <select className={input} value={params.reported_mood} onChange={set('reported_mood')}>
              {DRIVER_STATE_OPTIONS.map((m) => <option key={m}>{m}</option>)}
            </select>
          </label>
          <label className={field}>
            Reported fatigue: {params.reported_fatigue}/100
            <input type="range" min="0" max="100" value={params.reported_fatigue} onChange={set('reported_fatigue')} />
          </label>
          <label className={field}>
            Hour of day (0–23.9)
            <input className={input} type="number" min="0" max="23.9" step="0.1" value={params.hour_of_day} onChange={set('hour_of_day')} />
          </label>
          <label className={field}>
            Continuous driving (min)
            <input className={input} type="number" min="0" value={params.continuous_driving_min} onChange={set('continuous_driving_min')} />
          </label>
          <label className={field}>
            Sleep last night (h, optional)
            <input className={input} type="number" min="0" max="24" step="0.5" value={params.sleep_hours} onChange={set('sleep_hours')} />
          </label>
          <label className={field}>
            Driver mode
            <select className={input} value={params.driver_mode} onChange={set('driver_mode')}>
              <option value="reported+model">Reported + wellness model (M11)</option>
              <option value="reported">Reported only</option>
            </select>
          </label>
        </div>
      </fieldset>

      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm text-on-surface font-semibold mb-1">Environment (typed here)</legend>
        <div className="grid grid-cols-2 gap-space-sm">
          <label className={field}>
            Weather
            <select className={input} value={params.weather} onChange={set('weather')}>
              {['Clear', 'Rain', 'Fog', 'Storm'].map((w) => <option key={w}>{w}</option>)}
            </select>
          </label>
          <label className={field}>
            Road
            <select className={input} value={params.road} onChange={set('road')}>
              {['Dry', 'Wet', 'Icy'].map((r) => <option key={r}>{r}</option>)}
            </select>
          </label>
          <label className={field}>
            Traffic density: {Number(params.traffic_density).toFixed(2)}
            <input type="range" min="0" max="1" step="0.01" value={params.traffic_density} onChange={set('traffic_density')} />
          </label>
          <label className={field}>
            Visibility (km)
            <input className={input} type="number" min="0" step="0.5" value={params.visibility_km} onChange={set('visibility_km')} />
          </label>
        </div>
      </fieldset>

      <div className="flex flex-col gap-2 text-xs text-on-surface-variant">
        <label className="flex items-start gap-2">
          <input type="checkbox" checked={explain} onChange={(e) => setExplain(e.target.checked)} className="mt-0.5" />
          <span>
            Add a plain-language explanation (Llama 3, local). It only re-words the decision and is checked; the first call after
            start-up can take about a minute.
          </span>
        </label>
        <label className="flex items-start gap-2">
          <input type="checkbox" checked={store} onChange={(e) => setStore(e.target.checked)} className="mt-0.5" />
          <span>Save this assessment to the history (Supabase, flagged as demo data).</span>
        </label>
      </div>

      <button
        type="submit"
        disabled={disabled || running}
        className="px-6 py-3 rounded-xl bg-primary-container text-on-primary-container text-sm font-semibold flex items-center justify-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed hover:brightness-110"
      >
        <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{running ? 'hourglass_top' : 'play_arrow'}</span>
        {running ? 'Running assessment…' : 'Run assessment on the backend'}
      </button>
    </form>
  );
}
