# CARA backend: API, digital twins and decision engine

- `app/` is the **FastAPI service**: input validation, endpoints and model preloading.
- `cara_core/` is the framework-independent core (twins and decision engine). It can also be called directly from
  Python.
- The trained models are loaded from `ml/models/` (see `ml/MODEL_REGISTRY.md`).

## Start the API

```bash
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000      # add --reload while developing
```

- **Interactive docs:** http://127.0.0.1:8000/docs. Every endpoint can be tried in the browser there.
- **Start-up:** all models load at start-up (about 10 s). Set `CARA_PRELOAD_MODELS=0` to load them on first use.
- **Browser access:** allowed origins come from `CARA_CORS_ORIGINS`. The default is the Vite dev server,
  `http://localhost:5173`.
- **Network:** the server binds to `127.0.0.1`, so it is only reachable from this computer.
- **Storage (optional):** Supabase. Without it everything still works and responses say `"stored": false`
  (see "Supabase storage" below).

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Status, and which models are loaded or unavailable |
| GET | `/models` | All 13 models, with data label, inputs and model card path |
| POST | `/environment/ers` | Environmental Risk Score (weighted score, draft Eq. 2) |
| POST | `/vehicle/assess` | Component health (models or direct values), VHS, expected error, battery forecast |
| POST | `/driver/assess?mode=` | Driver condition: reported mood + wellness model (optional stress model) |
| POST | `/decision` | Table II rules on direct inputs (the same as the frontend sandbox) |
| POST | `/assess` | Full assessment: three twins → decision engine → snapshot + `explanation_facts` for the LLM |
| GET | `/demo/options`, `/demo/snapshot` | End-to-end demo on real NASA / VED records and the labelled synthetic wear data |
| POST | `/explain` | Plain-language explanation of a decision from its `explanation_facts` (Llama 3, checked) |
| POST | `/auth/register` | Create an account (login ID + password, optional name; no e-mail verification) and sign in. 5 per address per 10 min |
| POST | `/auth/login`, `/auth/refresh`, `/auth/logout` | Sign in with a login ID and password (Supabase Auth); refresh or end the session |
| POST | `/me/password` | **Signed in.** Change the password (`current_password`, `new_password` 8-72). Wrong current password = 403 (not 401, so the app does not sign out). 5 tries per driver per 10 min. Returns a fresh session |
| GET | `/apps/youtube/search?q=&kind=video` or `music` | **Signed in.** YouTube search (official Data API v3, embeddable videos only; `music` = YouTube's Music category). 60 per driver per 10 min, cached 1 h. 503 without a key |
| GET | `/apps/youtube/status` | **Signed in.** `{"search_enabled": true/false}` |
| GET / PUT | `/me` | **Signed in.** The driver's profile: display name, vehicle name, settings |
| PUT / DELETE | `/me/avatar` | **Signed in.** Upload (PNG / JPEG / WebP data URL, checked, max 280 KB) or remove the avatar photo |
| GET / DELETE | `/assessments?limit=` | **Signed in.** The driver's own stored assessments; DELETE clears them all |
| GET | `/assessments/{id}` | **Signed in.** One of the driver's stored assessments with its full snapshot |
| GET | `/insights?days=` | **Signed in.** Journey Insights: summary of the driver's own stored assessments |

`/assess`, `/demo/snapshot` and `/demo/random` save their result only when called with `?store=true` (demo rows are
flagged `is_demo`). With an `Authorization: Bearer <access token>` header the row belongs to that driver. The response
then has `"storage": {"stored": true, "id": ..., "owner": "<login id>"}`.

**Errors:**
- 422: invalid input, with the reason (unknown fields are rejected too).
- 503: a model file is missing (run the training pipeline), or storage is not configured (`/assessments`).
- 502: Supabase returned an error (`/assessments`). A storage failure never blocks or changes an assessment.
- 401: sign-in needed, wrong login ID / password, or the session has ended. A token that is sent but invalid is
  always refused (never silently treated as anonymous).

## YouTube search key (free, for the Apps screen)

Search needs a free **YouTube Data API v3** key (no payment card is needed; about 100 searches a day):

1. Open https://console.cloud.google.com/ and sign in with a Google account.
2. Create a project (project menu at the top -> **New project**, e.g. "CARA").
3. **APIs & Services -> Library**, search **YouTube Data API v3**, press **Enable**.
4. **APIs & Services -> Credentials -> Create credentials -> API key**, copy the key.
5. Recommended: edit the key -> **API restrictions -> Restrict key -> YouTube Data API v3** -> Save.
6. Add `YOUTUBE_API_KEY=<the key>` to `backend/.env` and restart CARA.

The key stays on the server; the browser only talks to `/apps/youtube/search`.

## Sign in with Google (optional: "My YouTube" in the YouTube app)

Once a driver signs in with Google, the YouTube app also shows that Google account's **subscriptions**,
**playlists** and **liked videos** ("show my subscriptions", "play my liked videos", "open my Drive playlist").
Access is **read-only** (`youtube.readonly`): CARA cannot post, like, subscribe or delete anything.

**One-time setup**, in the same Google Cloud project as the YouTube key:

1. https://console.cloud.google.com/ -> menu -> **Google Auth Platform** (older consoles: **APIs & Services -> OAuth
   consent screen**) -> **Get started**.
   - App name: `CARA`. Support e-mail: your own address.
   - Audience: **External**.
   - Contact e-mail: your own address. Accept the policy and press **Create**.
2. **Audience -> Test users -> Add users**. Add the Google account that owns your YouTube channel.
3. **Clients -> Create client**. Application type: **Desktop app**. Name: `CARA desktop`. Press **Create**.
   Copy the **Client ID** and the **Client secret**.
4. Add them to `backend/.env`, then restart CARA:
   ```
   YOUTUBE_OAUTH_CLIENT_ID=<client id>.apps.googleusercontent.com
   YOUTUBE_OAUTH_CLIENT_SECRET=<client secret>
   ```
5. In CARA, open **Apps -> YouTube** and press **Sign in with Google**. Google's own page opens in a small window.
   Choose the account, allow "See your YouTube account", and the window closes itself.

**How it works.** Google's sign-in comes back to this laptop only, to `http://127.0.0.1:8000/` (a desktop-app
"loopback" redirect, protected with PKCE and a one-time state).

**Where your login is stored.** The long-lived token is kept in `%LOCALAPPDATA%\CARA\youtube_accounts.json`. It is
encrypted with Windows DPAPI, so only your Windows user on this laptop can read it. It is never kept in git or
Supabase. **Sign out** (on the YouTube screen, or "sign out of YouTube") cancels CARA's access at Google and deletes
the token.

**7-day limit.** While the Google Cloud app's publishing status is **Testing**, Google ends the sign-in after
**7 days**. CARA then asks you to sign in again. To avoid that, press **Audience -> Publish app**. Google then shows
"Google hasn't verified this app" when you sign in: choose **Advanced -> Go to CARA**. That is normal for a
personal app that Google has not reviewed.

Each "My YouTube" list costs 1 unit of the daily YouTube quota.

## Sign-in and test accounts

Drivers sign in with a **login ID and password only**, and can create their own account on the sign-in page
("Create account", `POST /auth/register`). There is no e-mail verification and no e-mail password reset (research
prototype); a signed-in driver can change their password on the Profile page (`POST /me/password`). Sign-up is rate-limited to 5 new accounts per client address per 10 minutes. Passwords are stored and checked by **Supabase Auth**; the API never sees a password hash. A login ID such
as `testdriver` is mapped to the address `testdriver@cara.test` (`.test` is reserved, so no mail can ever go there).

Test accounts can also be created (already confirmed) from the repository root:

```
python backend/scripts/create_test_user.py <login-id>        # asks for the password (min 8 characters)
```

Profiles live in `public.driver_profiles` (migration `20261209120000_driver_profiles.sql`): display name, vehicle
name, avatar (a 256 × 256 JPEG data URL made in the browser, re-checked by the API: real PNG / JPEG / WebP bytes
only, no SVG) and settings (voice on/off, voice, speed, pitch, auto-save, explanation default, notification level).
Row-level security is on for both tables. **Checked live on 2026-12-09:** with the public (anon / publishable) key,
`driver_profiles` and `assessments` return 0 rows and inserts are refused (401).

## Model explanations (why each model predicted what it did)

Every model-based component in a snapshot (`vehicle.components.<battery|engine|brakes|tires>`) and the wellness result
(`driver.wellness_model`) carries an `attribution` object (`cara_core/attribution.py`): `base_value` (the model's
average), `prediction`, the six inputs with the largest push (`top`: feature, readable label, input value,
contribution), the rest together (`other_features`), the `method`, and `additivity_error` (base + contributions -
prediction, about 0). Engine (XGBoost): exact TreeSHAP via `pred_contribs=True`. Random forests: decision-path
attribution (Saabas), averaged over the trees; full TreeSHAP in pure Python over up to 1.9 million nodes per forest is
too slow per request, and this method is known to give more credit to features split near the root. For the wellness
classifier it explains the probability of the class shown. About 0.5 s per full assessment in total. An explainer
failure gives `{"method": "unavailable"}` and never breaks the assessment. It explains the model, not the real car or
driver, and plays no part in the advice.

## Explanations (Llama 3 via Ollama, through LangChain)

`/assess?explain=true`, `/demo/snapshot?explain=true` and `/explain` add an `explanation` object.

- **The LLM only re-words.** It receives only `explanation_facts` (the decided recommendation and the facts behind
  it). The recommendation comes from the deterministic Table II rules and is never changed by the LLM.
- **Every LLM text is checked before it is shown** (`app/explainer.py`). It must:
  - state the decided recommendation word for word;
  - not name any other recommendation;
  - use only numbers that appear in the facts;
  - contain no medical, diagnostic or face/camera wording;
  - stay under 900 characters.
- **If any check fails, or Ollama is not running,** the response uses a fixed template sentence instead. `source`
  says which one was used (`"llm"` or `"template"`), and `fallback_reason` says why. Rejected text is returned as
  `rejected_llm_text` for evaluation only, never as the explanation.
- **Setup:** install Ollama (https://ollama.com), then run `ollama pull llama3:8b` once. It is free and runs locally.
  `/health` shows `llm.reachable` and `llm.model_pulled`.
- **Settings:** `CARA_LLM_MODEL` (default `llama3:8b`), `CARA_OLLAMA_URL` (default `http://127.0.0.1:11434`),
  `CARA_LLM_TIMEOUT` (default 120 s) and `CARA_LLM_ENABLED=0` (always use the template).
- **Speed:** about 1.8 s median on an RTX 3050 laptop GPU. The first call loads the model (about 50 s). On a CPU
  only, expect tens of seconds, so explanations are only made when asked for.
- **Evaluation (genuine runs):** `python backend/evaluation/llm_explanation_eval.py <seed> <name>`.
  - Results, history and limitations: `evaluation/reports/llm_explanations_review.md`.
  - On a fresh set of 30 cases, 28 LLM texts passed and 2 were blocked.
  - The checks are word lists and number matching, so they are a safety net, not proof.

## Supabase storage

1. Create a free Supabase project (account: the project owner's own).
2. Apply `supabase/migrations/20261207120000_create_assessments.sql`, either in the project's SQL editor or with the
   CLI from the repository root: `npx supabase@latest login`, `npx supabase@latest link --project-ref <ref>`,
   `npx supabase@latest db push --remote` (without `--remote` the CLI targets a local Docker stack). It creates `public.assessments` with **row-level security on**: anonymous clients can do
   nothing, signed-in users may only read their own rows, and no client may insert, update or delete.
3. Copy `backend/.env.example` to `backend/.env` (git ignores it) and fill in `SUPABASE_URL` and
   `SUPABASE_SECRET_KEY` (Project Settings → API keys → secret key, `sb_secret_...`).
4. Restart the API. `/health` shows `"storage_configured": true`.

The secret key bypasses row-level security, so it is read **only by the backend** from the environment. It must
never go into frontend code, logs or git; error messages from storage never contain it (tested).
Tests use a fake Supabase (`tests/test_storage.py`), so no real project is needed to run them.

**Every response** carries a `disclaimer`. The recommendation always comes from the deterministic decision engine.

**Measured on this machine (CPU):**
- `/decision`: about 0.02 s.
- `/demo/snapshot`: about 0.8 s, running all models.

```
backend/
├── app/                     FastAPI service: main.py (endpoints), schemas.py (validation), services.py, settings.py,
│                            auth.py (sign-in via Supabase Auth), profiles.py (profile, avatar, Journey Insights)
├── scripts/create_test_user.py   creates a confirmed test login (no e-mail verification)
├── cara_core/
│   ├── config.py            VHS / ERS weights, Table II thresholds, model names (mirrored from the frontend)
│   ├── model_store.py       loads and caches trained model bundles
│   ├── vehicle_twin.py      battery (M01 + M03 next-check forecast), engine (M05), brakes (M07), tyres (M09)
│   │                        -> VHS (Eq. 1); every model value carries its expected error and a confidence flag
│   ├── driver_twin.py       reported mood + wellness model M11 (high-risk threshold); optional stress model M12
│   ├── telematics.py        raw speed trace -> trip statistics, driver behaviour, brake/tyre driving windows
│   ├── demo_scenarios.py    labelled demo inputs from real NASA engines / battery cells and VED trips
│   ├── environment_twin.py  Environmental Risk Score (Eq. 2): weighted score, not a trained model
│   ├── decision_engine.py   Table II rules, deterministic, advisory only
│   ├── attribution.py       per-prediction explanations (TreeSHAP / decision-path), additive
│   └── aggregator.py        runs all twins + decision engine -> one snapshot (+ facts for the LLM)
└── tests/
    ├── test_decision_engine.py    rules, formulas, and parity with the frontend JavaScript (1,050 cases)
    ├── test_twins_models.py       twins reproduce each model's saved held-out predictions from raw inputs
    ├── test_telematics.py         live trip statistics identical to preprocessing on 86 real VED trips
    ├── test_forecast_and_demo.py  battery LSTM inputs = training windows; demos; confidence flags; M12 parity
    ├── test_api.py                every endpoint: valid requests, rejected invalid input, full demo snapshot
    ├── test_storage.py            Supabase storage (fake PostgREST): owner per row, drivers see only their own rows
    ├── test_account.py            sign-in (fake Supabase Auth), profile, avatar checks, settings, Journey Insights,
    │                              change password
    ├── test_attribution.py        model explanations add up exactly to each prediction (3 random scenarios)
    ├── test_youtube.py            YouTube search for the Apps screen (fake YouTube Data API)
    ├── test_conversation.py       conversation rules and checks (Emergency wording, driver's name, ...)
    └── js_parity/run_frontend_rules.mjs
```

## Run

```bash
pip install -r backend/requirements.txt              # exact versions the models were saved with
python -m unittest discover -s backend/tests -v      # Node.js needed for the frontend parity test
```

```python
import sys; sys.path.insert(0, "backend")
from cara_core import *

snapshot = CaraAggregator().assess(
    VehicleObservation(battery=DirectValue(94, "simulated"), engine=DirectValue(98, "simulated"),
                       brakes=DirectValue(91, "simulated"), tires=DirectValue(95, "simulated")),
    DriverObservation(reported_mood="Normal", reported_fatigue=85, hour_of_day=3.0, continuous_driving_min=240,
                      sleep_hours=4, behaviour={"harsh_brakes_per_100km": 4, "harsh_accels_per_100km": 2,
                                                "speed_std_kmh": 20, "stops_per_km": 0.5}),
    EnvironmentObservation("Rain", "Wet", visibility_km=7.5, traffic_density=0.42),
)
snapshot["decision"]["recommendation"]   # 'Take Rest': the wellness model flags high risk (4 h sleep, 3 a.m.) although the driver reported 'Normal'
```

## Design rules this code enforces

- **The safety decision is deterministic.** `decision_engine.py` applies Table II exactly as the frontend does (parity
  tested). ML models only supply component health and the driver condition; the LLM (later phase) receives only
  `snapshot["explanation_facts"]` and may only explain the outcome.
- **The model can add a driver warning but never remove one.** In mode `reported+model` (default), the driver counts as
  Tired or agitated if the reported mood *or* the wellness model says so. Mode `reported` uses the mood only,
  identical to the frontend prototype.
- **Provenance travels with every value.** Each component reports `source` (`model`, or the given source such as
  `simulated`) and the model's data label (REAL / PROXY / SYNTHETIC), so the UI can label simulated information.
- **Not a diagnosis, and no facial emotion recognition.** Mood and fatigue are self-reported inputs.
- **ERS is a weighted score.** `cara_env_risk_weighted_v1` uses the draft's weights unchanged. The evidence report
  `ml/analysis/reports/ers_evidence.md` compares them with real UK collision and I-94 traffic data.

## Demo data (software-only project)

There is no car to read from, so `demo_scenarios.py` feeds the twins **real public records**: NASA C-MAPSS test
engines, NASA battery cells and recorded VED trips. It returns a `demo_label` (for example "DEMONSTRATION: NASA
C-MAPSS test engine FD001_031 ... not a car engine") and the true value, so the UI can show prediction vs truth.
Nothing in the demo is invented.

## Inputs each twin needs (for model-based values)

| Component | Input | Note |
|---|---|---|
| Battery | the 10 M01 features (charge throughput, cycles, days, temperatures, charge/discharge statistics) | lab Li-ion cells |
| Engine | C-MAPSS-format sensor history (cycle, 3 operating settings, 14 sensors) + fault-mode count | PROXY: demo with NASA test engines |
| Brakes | vehicle type and mass, km since pad replacement, driving windows since replacement | windows from trip statistics |
| Tyres | as brakes + TPMS pressure, days since inflation | |
| Battery forecast | at least 4 capacity checks (SOH, cumulative Ah) + Ah planned until the next check | next check only |
| Driver | reported mood and fatigue (0-100), decimal hour, minutes driving, and the current trip's speed trace (`trip_samples`) or the 4 behaviour statistics; sleep and heart rate optional | without behaviour data the twin falls back to the reported mood |
| Driver stress (optional) | 60-s physiology window (heart rate, foot skin conductance, respiration, EMG) + the driver's rest baseline | informational; not used by Table II |
| Environment | weather (Clear/Rain/Fog/Storm), road (Dry/Wet/Icy), visibility km, traffic density 0-1 or vehicles per hour | |
