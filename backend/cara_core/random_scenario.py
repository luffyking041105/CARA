"""Random test scenarios for demonstrations (GET /demo/random).

Each scenario combines:
  * REAL / PROXY / SYNTHETIC vehicle records picked at random from the models' own datasets (a NASA C-MAPSS test
    engine, a NASA battery cell at a capacity check, a vehicle inspection from the labelled synthetic wear set, a
    recorded VED trip), so the trained models predict on data of the kind they were built for; and
  * RANDOMLY GENERATED (simulated) driver self-reports and environment conditions.
Nothing here is a measurement of a real drive. The scenario says so in `label`.

The same seed always gives the same scenario, so a demonstration can be repeated exactly.
"""

from __future__ import annotations

import random

from . import demo_scenarios as demo

MOODS = ["Normal", "Happy", "Tired", "Angry", "Stressed"]
# Prototype choice: most drivers report feeling fine, so Normal/Happy are drawn more often than the three impaired
# moods. With uniform moods 40% of scenarios ended in Emergency Alert (150 seeds, 2026-12-08), which is not a useful
# demonstration mix. These weights are not based on driver statistics. With them and the consistent self-reports
# below, 200 seeds gave: Vehicle Service 58, Emergency Alert 52, Slow Down 49, Safe Driving 24, Take Rest 17.
MOOD_WEIGHTS = [40, 20, 14, 13, 13]
# Plausible road surface for each weather (prototype choice; the paper defines only the categories).
ROADS = {"Clear": ["Dry", "Dry", "Wet"], "Rain": ["Wet"], "Fog": ["Dry", "Wet"], "Storm": ["Wet", "Icy"]}
# Visibility range in km per weather (prototype choice, inside the 0-10 km range the ERS uses).
VISIBILITY = {"Clear": (8.0, 10.0), "Rain": (3.0, 8.0), "Fog": (0.2, 2.0), "Storm": (0.5, 4.0)}
TRIPS = 4

LABEL = ("RANDOM TEST SCENARIO: vehicle records are picked at random from the models' datasets (labelled real, proxy "
         "or synthetic on each value); driver self-reports and environment conditions are randomly generated "
         "(simulated), not measured.")


def random_scenario(seed: int | None = None) -> dict:
    """Parameters for the demo snapshot, plus the seed and a label."""
    if seed is None:
        seed = random.SystemRandom().randrange(1, 10**9)
    rng = random.Random(seed)

    cell = rng.choice(demo.battery_cells())
    lo, hi = demo.battery_check_range(cell)
    wear_vehicle = rng.choice(demo.wear_vehicle_ids())
    weather = rng.choice(list(ROADS))
    vis_lo, vis_hi = VISIBILITY[weather]
    mood = rng.choices(MOODS, weights=MOOD_WEIGHTS)[0]

    params = {
        "engine_id": rng.choice(demo.engine_ids()),
        "battery_cell": cell,
        "battery_check": rng.randint(lo, hi),
        "wear_vehicle": int(wear_vehicle),
        "wear_snapshot": rng.randrange(demo.wear_snapshot_count(wear_vehicle)),
        "trip": rng.randrange(TRIPS),
        "reported_mood": mood,
        # Self-reports are kept consistent with each other (prototype choice): a driver who reports Tired also
        # reports high fatigue; most trips are in the daytime, under about 2 hours, after a normal night's sleep.
        "reported_fatigue": round(rng.uniform(55, 95) if mood == "Tired" else rng.uniform(5, 45)),
        "hour_of_day": round(rng.uniform(6, 22) if rng.random() < 0.8 else rng.uniform(22, 30) % 24, 1),
        "continuous_driving_min": round(rng.triangular(5, 240, 40)),
        "sleep_hours": (round(rng.uniform(6, 9) if rng.random() < 0.8 else rng.uniform(3.5, 6), 1)
                        if rng.random() < 0.8 else None),
        "weather": weather,
        "road": rng.choice(ROADS[weather]),
        "traffic_density": round(rng.uniform(0.05, 0.95), 2),
        "visibility_km": round(rng.uniform(vis_lo, vis_hi), 1),
    }
    return {"seed": seed, "params": params, "label": LABEL}
