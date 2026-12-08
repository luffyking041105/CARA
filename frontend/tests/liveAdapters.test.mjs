// Unit tests for utils/liveAdapters: backend snapshot -> screen props.
// Fixture: a real GET /demo/random?seed=7&explain=false response saved from the local API (tests/fixtures).
import test from 'node:test';
import assert from 'node:assert/strict';
import snap from './fixtures/snapshot_seed7.json';
import { liveDecision, liveComponents, liveSubsystems, liveDriver, liveInference, livePreset, liveVehicleKpis } from '../src/utils/liveAdapters.js';

test('decision is copied from the backend, not recomputed', () => {
  const d = liveDecision(snap);
  assert.equal(d.live, true);
  assert.equal(d.priority, snap.decision.priority);
  assert.equal(d.because, snap.decision.because);
  assert.equal(d.vhs, Math.round(snap.vehicle.vhs_exact * 10) / 10);
});

test('component health values are the model outputs (rounded to 0.1)', () => {
  const c = liveComponents(snap);
  for (const k of ['battery', 'brakes', 'engine', 'tires']) assert.ok(Math.abs(c[k] - snap.vehicle.health[k]) <= 0.05);
  assert.equal(liveSubsystems(snap).length, 4);
  assert.equal(liveVehicleKpis(snap)[3].value, `P${snap.decision.priority}`);
});

test('heart rate fill value is not shown when no heart rate was given', () => {
  const d = liveDriver(snap);
  assert.equal(snap.driver.wellness_model.inputs.hr_provided, 0);
  assert.equal(d.heartRateMeasured, false);
  assert.equal(d.heartRate, null);
});

test('driver values come from the wellness-model inputs', () => {
  const d = liveDriver(snap);
  const x = snap.driver.wellness_model.inputs;
  assert.equal(d.mood, snap.driver.reported_mood);
  assert.equal(d.reportedFatigue, x.reported_fatigue);
  assert.equal(d.sleepHours, x.sleep_hours);
  assert.match(d.hour, /^\d\d:\d\d$/);
  const inf = liveInference(snap);
  const p = snap.driver.wellness_model.probabilities[snap.driver.wellness_model.wellness_class];
  assert.equal(inf.score, Math.round(p * 100));
});

test('environment preset carries the backend ERS and inputs', () => {
  const p = livePreset(snap);
  assert.equal(p.live, true);
  assert.equal(p.ersExact, snap.environment.ers_exact);
  assert.equal(p.inputs.weatherCategory, snap.environment.inputs.weather);
  assert.deepEqual(p.contributions, snap.environment.contributions);
});
