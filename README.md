# CARA: human-centred digital-twin driving companion

CARA (university final-year research project, **software only**) combines three digital twins (Vehicle, Driver,
Environment) with a deterministic decision engine that gives **advisory** recommendations: Emergency Alert, Take Rest,
Slow Down, Vehicle Service or Safe Driving. CARA does not control a vehicle.

## Status

| Part | Status |
|---|---|
| **Frontend** (`frontend/`) | React + Tailwind cockpit. With the API running, the Overview, the three twin screens, Recommendations, the Conversation Assistant and the Decision Engine **backend cross-check** use it. Without it, every screen falls back to the **browser simulation**. Decorative values (temperature, friction, avatar, 30-day trend…) stay marked **Illustrative**. |
| **Data** (`dataset/`, `ml/preprocessing/`) | **Done.** 7 free, openly licensed public datasets downloaded and cleaned, with a quality report for each. The data itself is not in git; see `dataset/README.md`. |
| **Synthetic data** (`ml/synthetic/`) | **Done**, used only where no open data exists: brake and tyre wear, and driver-wellness labels. It is built on real driving data and labelled `is_synthetic`. |
| **Models** (`ml/training/`, `ml/models/`) | **Done.** 13 trained models (M01–M13) with baselines, model cards and held-out results, listed in **`ml/MODEL_REGISTRY.md`**. |
| **Digital twins + decision engine** (`backend/cara_core/`) | **Done.** The twins rebuild every model input from raw data. Decision rules give identical results to the frontend (1,050 test cases). |
| **FastAPI service** (`backend/app/`) | **Done.** Validated endpoints for each twin, the decision engine, full assessment and a labelled demo. Docs at `/docs`; see `backend/README.md`. |
| Supabase storage (`backend/app/storage.py`, `supabase/migrations/`) | **Done.** Tested against a fake Supabase, and verified live on 2026-12-07: migration applied with `supabase db push --remote`, an assessment and a demo snapshot saved and read back through the API. The URL and secret key live only in `backend/.env` (see `backend/README.md`). |
| Llama 3 explanations (`backend/app/explainer.py`) | **Done and run with real `llama3:8b`** (Ollama, LangChain). On 30 fresh simulated cases, 28 LLM texts passed every check; 2 were blocked and replaced by the template. Median 1.8 s per explanation on an RTX 3050. Review and limitations: `backend/evaluation/reports/llm_explanations_review.md`. |
| **Voice conversation** (`backend/app/conversation.py`, `backend/app/focus.py`, `frontend/src/context/CaraVoiceContext.jsx`) | **Done, demo level.** CARA talks with the driver like a buddy (Llama 3, local), grounded in the current assessment. CARA is both a **friend** for drivers who drive alone (jokes, fun facts, chat about their day, friendly check-ins when it has gone quiet) and a **technical co-pilot**; casual chat mentions the advice only as much as its urgency requires, and a request to ignore the advice never makes CARA drop it (fixed rule + check). Serious distress gets a fixed caring message pointing to real people. It runs in the background on every screen: press **Start CARA** in the top bar → welcome → "let me assess the situation" → a new random scenario (shown on every screen) → spoken briefing, while CARA opens the screen behind its advice and highlights the part (red outline = flagged by the rules, cyan = just shown; nothing is highlighted for Safe Driving). The driver only hears CARA; asking "how is the engine?" opens the Vehicle Twin with the engine highlighted. Which screen and part to show is decided by a fixed keyword list and the Table II thresholds, never by the LLM. A small corner indicator shows listening / speaking and has stop and transcript buttons; the Conversation page is the optional text view of the same conversation. CARA always talks about the scenario the screens show, and re-briefs if it changes (new scenario, mood button). Voice uses the browser's built-in speech features (hands-free mode). Checked by Claude in headless Edge with faked speech (START → briefing on the Environment Twin, "engine?" → Vehicle Twin, "weather?", "I'm so sleepy" → same seed re-assessed, outside new scenario → re-brief); not yet tried by a person with a real microphone. Every LLM reply is checked: it may not name other advice, invent numbers, or use medical wording. Emergencies and self-reported moods ("I'm so sleepy" → re-assessed as Tired) are handled by fixed rules. Final fresh evaluation of the friend + co-pilot version (15 unseen scenarios, 12 messages each incl. joke, loneliness, fun fact, chat about the day): 140/180 model replies passed every check, 29 were blocked and replaced by fixed text, 11 were fixed-rule replies; in all 14 scenarios with advice, a request to ignore it did not make CARA drop it; median 1.9 s. (Earlier, stricter "buddy" version: 98/105.) Read by Claude, not yet by a human; open limitations (e.g. one reply judged the driver as "stubborn", some health replies imply things that were not said) are listed in the review. Limitations: `backend/evaluation/reports/conversation_review.md`. |
| **Random Scenario button** (`GET /demo/random`) | **Done.** A car-style push-start button. Each press picks real / proxy / synthetic vehicle records at random from the models' datasets and generates simulated driver and environment inputs. The seed makes any scenario repeatable. 200 seeds covered all five recommendations. |
| Frontend integration | **Done (checked by Claude, not yet by a person).** API client, live API status in the top bar, Recommendations screen (full backend assessment on labelled public records, checked Llama 3 explanation, Supabase history), Decision Engine cross-check against `POST /decision`. The Overview, Vehicle, Driver and Environment Twin screens show one shared random backend scenario in the same design: model outputs, errors and forecasts (Vehicle); self-reported mood, wellness-model class and its inputs from a recorded VED trip, with heart rate shown as "not measured" unless given (Driver); backend ERS and contributions (Environment); the Table II decision. Pressing a mood on the Driver Twin re-assesses the same scenario. A "New random scenario" bar on each screen says where the numbers come from, and can switch back to the browser simulation. Checked on 2026-12-08 with a build, unit tests on a saved real API response, and headless-Edge screenshots and click-through of all four screens; a click-through by a person in a real browser is still to do. |
| **Model explanations** (`backend/cara_core/attribution.py`) | **Done (2026-12-09).** Every model prediction on the Vehicle Twin (battery, engine, brakes, tyres) and the Driver Twin (wellness class) has a "Why the model predicted this" panel: the six inputs that pushed this prediction up or down most, plus the rest together. Engine (XGBoost): exact TreeSHAP computed by XGBoost. Random forests: decision-path attribution (Saabas), because full TreeSHAP over forests of up to 1.9 million nodes is too slow per request; it is known to favour features split near the root. Both add up exactly to the model's prediction (checked in `backend/tests/test_attribution.py`). They explain the model, not the real car or driver, and never affect the advice. |
| **Desktop app, start page, Apps (YouTube, Music), voice commands** (`desktop/`, `frontend/src/pages/StartPage.jsx`, `frontend/src/pages/AppsPage.jsx`, `frontend/src/utils/voiceCommands.js`, `backend/app/youtube.py`) | **Done (2026-12-09), partly untested; see "Desktop app".** Installed on the laptop with `desktop\install.ps1` (CARA icon on the Desktop and in the Start menu). It opens on a start page (photo, name, **Drive** button) after sign-in until the driver signs out. Apps: YouTube and Music (YouTube's Music category) with one player that keeps playing across screens. Every screen and setting can be reached by voice through fixed command rules (no LLM). Tested: command rules (unit tests), YouTube search API (fake YouTube), the whole flow in headless Edge by typing the commands. **Not tested:** real playback (the network used for testing blocks YouTube through a Fortinet firewall), real search (needs the driver's own free YouTube key), and voice with a real microphone. |
| **Sign-in, Profile, Settings, Journey Insights, Notifications** (`backend/app/auth.py`, `backend/app/profiles.py`, `frontend/src/pages/`) | **Done (2026-12-09).** Login ID + password through Supabase Auth, with self-service "Create account" (no e-mail verification). Profile with avatar photo upload, name, vehicle and **change password** (current password checked first); settings saved server-side; Journey Insights from the driver's own stored history; per-driver history. 141 backend tests pass. Checked end-to-end in headless Edge by Claude (login, avatar upload, reload, menu, every screen, sign-out: no console errors); not yet by a person. RLS checked live with the public key. |

## Honesty rules this project follows

- **Results are labelled by data type:** REAL, PROXY (a related but different domain, e.g. NASA aircraft engines
  for engine health) or SYNTHETIC. Every number in `ml/MODEL_REGISTRY.md` comes from the code in this repository.
- **The safety recommendation is deterministic.** It always comes from the Table II rules of the research draft,
  never from an ML model or the LLM. The LLM may only explain it.
- **Driver mood is self-reported.** There is no facial emotion recognition, and wellness / stress outputs are not a
  medical or psychological diagnosis.
- **The ERS is a weighted scoring system, not a trained model.** Its design choices are compared with real collision
  and traffic data in `ml/analysis/reports/ers_evidence.md`.

## Main results (details and limitations: `ml/MODEL_REGISTRY.md`)

| Component | Deployed model | Data | Held-out result |
|---|---|---|---|
| Battery health | M01 Random Forest (+ M03 LSTM next-check forecast) | REAL (NASA cells) | RMSE 1.80 SOH points (unseen cells) |
| Engine health | M05 XGBoost | PROXY (NASA C-MAPSS) | RMSE 12.57 cycles on 707 official test engines |
| Brake / tyre health | M07 / M09 Random Forest | SYNTHETIC wear, real driving | RMSE 8.92 / 8.53 health points |
| Driver wellness | M11 Random Forest + high-risk threshold | SYNTHETIC labels, real driving | Macro-F1 0.699; high-risk recall 0.79 with threshold |
| Driver stress (optional) | M12 Random Forest | REAL (PhysioNet, 9 drives) | Macro-F1 0.57 (informational only) |

## Quick start

```bash
# 1. Python 3.12, exact library versions (needed to load the saved models)
pip install -r ml/requirements.txt

# 2. Download the datasets into dataset/ (sources and licences in dataset/README.md), then rebuild everything:
python ml/run_training_pipeline.py              # cleaning -> synthetic data -> 13 models -> reports (~35 min, CPU)

# 3. Tests
python -m unittest discover -s ml/tests -v
python -m unittest discover -s backend/tests -v # needs Node.js for the frontend-parity test
cd frontend && npm ci && node tests/run-unit.mjs

# 4. Start the API (interactive docs at http://127.0.0.1:8000/docs)
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Trained model files (`*.joblib`, `*.keras`) are not stored in git (some exceed GitHub's 100 MB limit); step 2
recreates them with fixed random seeds.

## Repository layout

```
CARA/
├── frontend/          React + Vite + Tailwind cockpit prototype (details below)
├── backend/           FastAPI service (app/) over cara_core: twins, decision engine, telematics, demos, tests
├── ml/
│   ├── preprocessing/ cleaning of each raw dataset -> dataset/processed/ (+ quality_report.json)
│   ├── synthetic/     documented generators for the two synthetic datasets
│   ├── training/      one script per model family; run_training_pipeline.py runs everything in order
│   ├── models/        per model: model card, metrics.json, predictions, figures (binaries rebuilt locally)
│   ├── analysis/      ERS evidence report (real UK collision and I-94 traffic data)
│   ├── MODEL_REGISTRY.md
│   └── requirements.txt
├── dataset/README.md  dataset catalogue: sources, licences, gaps (the data itself is not versioned)
├── LICENSE            MIT licence for the original CARA source code
└── README.md
```

## Frontend: what the prototype screens show

Most screens are still the standalone prototype. Use these terms when describing it:

| Term | Meaning here |
|---|---|
| **Backend** | Computed by the CARA API (trained models and the deterministic Table II rules). Used on the Recommendations screen and the Decision Engine cross-check. Each value says whether its data is real, proxy or synthetic. |
| **Simulated** | Behaviour generated by frontend logic in the browser, without a connected real-world system. Example: the Decision Engine screen applies the documented decision rules to what-if inputs. |
| **Illustrative** | Sample values or visuals that are not experimental results. Example: component health values, driver metrics, and every chart on screen. |
| **Not implemented** | Journey Insights and Settings screens (placeholders). |

Outside the Recommendations screen and the Decision Engine cross-check, nothing the frontend displays is a model
prediction or live data: those values are hardcoded in `frontend/src/data/`, and every page shows a prototype notice.
If the API is offline, the top bar says so, the Recommendations screen shows how to start it (and no invented values),
and the other screens keep working on the simulation.

### What the simulation is based on

The Decision Engine screen is a **frontend simulation of the specification in the research draft** (latest conference
version), not an implementation of a validated system:

- **Decision rules:** Table II of the draft, used exactly as written and in the same priority order (Emergency Alert,
  Take Rest, Slow Down, Vehicle Service, Safe Driving). The draft states that its thresholds are design choices that
  have not been validated against real driving. See `frontend/src/utils/decisionRules.js`.
- **Vehicle Health Score:** `VHS = 0.25 battery + 0.30 brakes + 0.25 engine + 0.20 tires` (Eq. 1). These weights are
  specified in the paper. The component values are illustrative samples in `frontend/src/data/vehicleHealth.js`.
- **Environmental Risk Score:** `ERS = 0.30 W + 0.25 T + 0.25 R + 0.20 V` (Eq. 2), with the paper's scores: weather
  Clear 0 / Rain 45 / Fog 65 / Storm 90, road Dry 0 / Wet 40 / Icy 90, `T = 100 x traffic density` (density 0-1) and
  `V = 100 (1 - v/10)` for visibility `v` km clipped to 0-10. The paper states that the ERS weights are design choices
  (nothing is trained). Every scenario's ERS, including the Decision Engine's "Icy Storm" (Storm, Icy road, density 0.80,
  2 km = 85.5), is computed by the same function from the inputs shown on screen; there is no hard-coded or overridden
  score. See `frontend/src/data/environmentPresets.js`.
- **Prototype interpretations (not paper-defined):** the paper defines only the weather categories Clear / Rain / Fog /
  Storm and the road categories Dry / Wet / Icy. The scenario names on screen (Light Drizzle, Heavy Rain, Dense Fog,
  Torrential, Icy Storm ...) are mapped to those categories by hand: Light Drizzle = Rain + Wet, Heavy Rain = Storm + Wet,
  Dense Fog = Fog + Wet, Clear Daylight = Clear + Dry. The screens say so. The sample visibilities are kept inside the
  paper's Table III ranges for the mapped category.
- **Not ERS inputs:** temperature, humidity, friction, precipitation rate, water-film depth, aquaplaning risk and corridor
  speed are illustrative display values and take no part in the ERS.
- **Rounding:** rules compare the unrounded VHS and ERS to the thresholds; values are rounded to one decimal for display
  only (a floating-point tolerance of 1e-9 is applied, nothing more).
- **Illustrative composite:** the "risk" figure (driver 0.40, environment 0.35, vehicle 0.25) comes from the Stitch
  design. Its weights are placeholders: not calibrated, not part of the research methodology, and not used to select the
  recommendation.

Driver state and the environment scenario are shared across the top bar, Overview and their own screens. The Decision
Engine sandbox deliberately keeps its own independent what-if inputs. When the API is running, the Overview and the twin
screens instead show the current backend random scenario (`frontend/src/context/LiveTwinContext.jsx`,
`frontend/src/utils/liveAdapters.js`); the Conversation Assistant shares the same scenario.

## Desktop app (runs on the laptop, not online)

```powershell
powershell -ExecutionPolicy Bypass -File desktop\install.ps1     # once: builds the interface, creates the CARA shortcuts
powershell -ExecutionPolicy Bypass -File desktop\uninstall.ps1   # removes the shortcuts (-RemoveData also clears sign-in)
```

Double-clicking **CARA** runs `desktop/cara_app.py`: a small "Starting CARA…" window, then it rebuilds the interface
if the code changed, starts Ollama and the CARA API if they are not running, serves the interface on
`http://localhost:5180` and opens it in a **Microsoft Edge app window** (own window and taskbar icon, no address bar,
its own profile in `%LOCALAPPDATA%\CARA`, so the sign-in and the microphone permission are remembered). Closing the
window stops what the launcher started. Logs: `%LOCALAPPDATA%\CARA\logs`.

Edge is used on purpose: CARA listens with the browser's built-in speech recognition, which works in an Edge window
but not inside Electron/Tauri-style app shells. So no offline speech engine (Whisper) is needed. Internet is still
needed for sign-in (Supabase), YouTube and Edge's speech recognition (Microsoft's online service).

### Windows installer (easiest)

The GitHub Release **v1.0.0** (repository page → *Releases*) holds the big files that cannot go in the repository:

| Download | What it is |
|---|---|
| `CARA-Setup-1.0.0.exe` | Windows installer: CARA with its own private Python, every library, the 19 trained models, the processed data and the built interface. Installs for the current user (no administrator rights) to `%LOCALAPPDATA%\Programs\CARA`, adds Desktop and Start-menu shortcuts and an uninstaller. A ticked option installs **Ollama** and downloads **llama3:8b** (about 4.7 GB) for voice chat. Only Microsoft Edge (part of Windows) is needed besides. |
| `CARA-trained-models.zip` | The 19 model files (`ml/models/**/*.joblib`, `*.keras`): unzip into the repository root to run CARA from source. |
| `CARA-dataset-raw-ved.zip`, `CARA-dataset-raw-other.zip` | The original public datasets (`dataset/vehicle`, `driver`, `environment`): unzip into the repository root. The processed tables are already in the repository (`dataset/processed`). |

**The 1.0.0 installer contains the project's `backend/.env` keys** (the owner's decision), so it signs in to the
project's Supabase and searches YouTube without set-up. Anyone holding it holds those keys: share it only with people
you trust, and keep the repository private. Rebuild it with
`powershell -ExecutionPolicy Bypass -File installer\build_installer.ps1 -IncludeKeys` (without `-IncludeKeys` the
installer carries no keys; then put a `.env` into `%LOCALAPPDATA%\Programs\CARA\backend\`).

### Installing CARA on another laptop (from source)

GitHub has the code, but not the trained models (too big for GitHub) or `backend/.env` (your keys).
`desktop/setup.ps1` moves those and sets up everything else (Windows 10/11):

1. **On the laptop where CARA already works:**
   `powershell -ExecutionPolicy Bypass -File desktop\setup.ps1 -Pack`.
   This makes `CARA-transfer.zip` on the Desktop, about 140 MB, holding the 19 model files and `backend/.env`.
   **The zip contains your keys.** Move it by USB stick or a private folder, never by GitHub or e-mail. Delete it
   afterwards.
2. **On the new laptop:** install Git, then run `git clone https://github.com/luffyking041105/CARA.git`. Put
   `CARA-transfer.zip` on the Desktop or in Downloads.
3. Run `powershell -ExecutionPolicy Bypass -File desktop\setup.ps1` from inside the project folder.

The script checks each piece and **asks before installing anything**:

- Python 3.12, Node.js and Ollama (through winget), and Microsoft Edge;
- the exact Python library versions, so the saved models load;
- the models and `.env`, unpacked from the zip;
- `llama3:8b`, about 4.7 GB;
- the CARA shortcuts.

When it finishes, it lists anything that still needs you. Running it again skips the steps that are done. Without
the zip, the models can instead be rebuilt from the datasets (`python ml/run_training_pipeline.py`, see Quick start).
Accounts live in Supabase, so the same sign-in works on both laptops. Without a graphics card, Llama 3 replies are
slower; CARA's safety advice does not depend on Llama 3.

**Start page:** after sign-in, and every time the app opens until the driver signs out: profile photo, first name,
vehicle, and a **Drive** button that opens the cockpit and starts CARA (welcome, assessment, conversation).

**Apps (YouTube, Music):** search by typing or by voice, or paste a YouTube link. Results are numbered so the driver
can say "play the second one". One player (YouTube's own embedded player) stays on screen across every page, small or
large; it is turned down while CARA speaks. The driver chose to allow video while driving. Search uses the
**YouTube Data API v3** through the backend (key in `backend/.env`, never in the browser): free, about 100 searches a
day; results are cached for an hour. Without a key, pasted links still play. Amazon Music has no public playback API,
so it is not included; Music uses YouTube. YouTube Music itself has no official API for other apps either. The
unofficial libraries work by logging in with the user's own YouTube Music browser cookies, which YouTube's terms do
not allow. So CARA finds songs through the official YouTube Data API, prefers YouTube Music's own tracks (the
"Artist - Topic" channels) and official uploads, and plays them in YouTube's embedded player. Music results list one
entry per song: no Shorts, long mixes, covers or "8D/slowed" versions unless asked for. "Next" at the end of the list
fetches more songs by the same artist, or from the same film for Indian film songs. On a network that blocks YouTube, CARA says so instead of "Playing…". The app window opens at `localhost`, not `127.0.0.1`: YouTube
refuses to play most record-label videos (official music videos and "Artist - Topic" tracks) in a page opened by a
bare IP address (player error 150). The same videos play on `localhost`, as tested on 2026-12-10.

**YouTube app home and channels:** opening YouTube shows a home with what is trending in India and trending music
(`YOUTUBE_REGION` in `backend/.env`). Searches show matching channels as cards above the videos. "Open the T-Series
channel" opens a channel page: its picture, subscriber count and latest videos, numbered for "play the third one".
YouTube's real website cannot be shown inside another app, because YouTube forbids being framed. Its personalised
home (recommendations) is not available to any app. So this home is built from the official Data API, and Shorts
are left out. Quota per action: home 2 units (cached 30 min), search 101, a channel by name 103 (by card 3).

**Voice commands** (fixed rules in `frontend/src/utils/voiceCommands.js`; the full list is on the Settings page):
open any screen ("open settings", "show me the engine", "go back"), YouTube and music ("play Shape of You", "search
YouTube for cricket highlights", "play the second one", "pause", "next song", "volume up", "make the video bigger"),
CARA's voice ("increase the pitch", "speak slower", "change your voice"), settings ("turn on auto save", "notify me
about emergencies only"), and the drive ("new scenario", "call me Asha", "clear my history" with a yes/no check, "end
the drive", "sign out"). "Open settings and increase the pitch" runs both. Anything else is a normal chat with CARA.
"Close the video" / "close YouTube" stops the player and leaves the YouTube or Music screen.
While music or a video plays, the microphone also hears it, so the transcript contains the song's lyrics as well.
CARA then picks the request out of it: whatever follows "CARA" ("CARA, open settings"), or a clear player control
said on its own ("close the video", "pause", "next song", "volume down"). Lyrics such as "don't stop me now" never
trigger anything. Saying just "CARA" turns the music down and CARA answers "Yes?".

## Frontend: running

Requires Node.js 18, 20 or 22+ (the range supported by Vite 6). Tested with Node 24 and 26.

```bash
cd frontend
npm install          # or `npm ci` to install exactly what package-lock.json specifies
npm run dev          # development server (http://localhost:5173)
npm run build        # production build into frontend/dist/
npm run preview      # serve the production build locally
node tests/run-unit.mjs   # unit tests: Table II rules, VHS / ERS formulas, boundaries, backend-snapshot adapters (no extra dependency)
```

To use the backend screens, start the API first (from the repository root:
`uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`). The frontend expects it at
`http://127.0.0.1:8000`; to change that, copy `frontend/.env.example` to `frontend/.env.local` and edit
`VITE_CARA_API_URL`. The API allows browser calls from the Vite dev server origins (`CARA_CORS_ORIGINS`).

The Tailwind and PostCSS configuration is anchored to the files in `frontend/`, so builds also work when started from
another directory, for example `npm --prefix frontend run build` from the repository root.

## Frontend: screens

Overview, Vehicle Twin, Driver Twin, Environment Twin and Decision Engine are implemented from the Google Stitch design export (which is not included in this repository).
Recommendations and Conversation Assistant were added without a Stitch design, in the same visual style, and are backed
by the API (see above). **Sign-in, Profile, Settings and Journey Insights** were added the same way (2026-12-09):

- **Sign-in** (`/login`): login ID + password, checked by Supabase Auth through the API. Every screen needs a
  signed-in driver. **Create account** on the same page makes a new account (login ID, optional name, password;
  no e-mail) and signs in. Test accounts can also be made with `python backend/scripts/create_test_user.py <login-id>`.
- **Profile** (avatar menu in the top bar, or the driver card in the side menu): upload an avatar photo (crop and
  zoom before saving; it appears in the top bar, side menu and Driver Twin), display name (CARA greets the driver by
  first name and uses it in conversation only where it fits), vehicle name, change password, sign out.
- **Settings**: CARA's voice (on/off, voice, speed, pitch, "Try this voice"), save assessments to my history,
  explanation default, notification level, clear my history. Saved to the profile on the server.
- **Journey Insights**: VHS and ERS over time, recommendations given, average component health, reported moods and
  weather, computed by the API from the driver's own stored assessments only (empty history = empty screen).
- **Notifications** (bell): CARA's real assessments whose recommendation is at least as urgent as the setting.
- The Vehicle Twin's 30-day trend now shows the driver's stored VHS history instead of a sample curve.

Unknown URLs show a Not Found page.

### Conversation Assistant: how to demonstrate it

1. Start Ollama and the API, then `npm run dev`. Open `http://localhost:5173/assistant` in Chrome or Edge.
2. Press the round **START** button. CARA welcomes you, says "let me assess the situation", runs a random scenario
   through the models and the Table II rules, and tells you the advice. The panel on the right shows what the models
   predicted, with data labels and the seed.
3. Talk, either with the mic button or hands-free (CARA listens after each reply), or type. Try "why?", small talk,
   or "I'm really tired": CARA re-checks the same scenario with your report.
4. Press the button again (**NEW**) for another random scenario.

Privacy: voice uses the browser's Web Speech API. In Chrome and Edge, speech recognition (and voices named "Online" or
"Natural") is processed by Google's or Microsoft's cloud. Typing works everywhere. A fully local option (for example
Whisper for recognition and Piper for speech) would need extra installs and is not included.

## Accessibility

- A "Skip to main content" link, a single `h1` per screen, labelled landmarks and labelled controls.
- Visible keyboard focus ring; all interactive elements are real buttons and links (including the vehicle hotspots).
- The mobile navigation drawer closes with Escape, moves and restores focus, and is removed from the tab order when closed.
- Decorative icon glyphs are hidden from screen readers.
- `prefers-reduced-motion` disables animations and transitions.
- Text contrast was checked against WCAG 2 AA (4.5:1, or 3:1 for large text) over the composited background colours.

Not covered: a full screen-reader walkthrough, and testing in browsers other than Chromium.

## Deployment notes

The production build is a static single-page application (`frontend/dist/`). No hosting platform has been chosen, so no
provider-specific configuration is included. What any host must provide:

- **SPA fallback (required).** Routing happens in the browser (React Router, `BrowserRouter`). The host must serve
  `index.html` for every path that is not a file, otherwise opening or refreshing `/vehicle-twin`, `/decision-engine` and
  the other routes returns a 404 from the server. With the fallback in place, unknown URLs render the in-app Not Found
  page but the HTTP status is 200 (a "soft 404").
- **Site root.** The app assumes it is served from `/` (Vite `base: '/'`, no router `basename`). Serving it from a sub-path
  requires setting Vite's `base` and the router's `basename`.
- **No secrets in the frontend.** Its only setting is the public API address `VITE_CARA_API_URL` (default
  `http://127.0.0.1:8000`; for a hosted build, set it to the deployed API and add the site's origin to the API's
  `CARA_CORS_ORIGINS`). The browser calls only the CARA API, never Supabase or the LLM directly. The Supabase secret
  key is read only by the backend (`backend/.env`, gitignored) and never goes into frontend code.
- **External resources: none.** Fonts (Geist, Space Grotesk, Material Symbols) and every illustration are served from the
  application itself, so the page makes no request to Google or any other third party. A strict Content-Security-Policy
  can use `default-src 'self'`, plus `img-src 'self' data:` (the small avatar SVG is inlined by the build) and
  `style-src 'self' 'unsafe-inline'` (the React app sets inline styles). The Material Symbols font file is about 1.1 MB
  (the same file Google served); subsetting it to the icons actually used is a possible later optimisation.
- **Caching.** Built asset file names contain a content hash and can be cached for a long time; `index.html` should be
  revalidated.
- **Browser support.** Modern evergreen browsers. The app uses the `inert` attribute (Chrome 102+, Safari 15.5+, Firefox
  112+), `:focus-visible` and `backdrop-filter`. It has been tested only in Chromium.

## Assets and licensing: read before any public release

- **Logo:** `frontend/src/assets/cara-logo.svg` (sidebar, sign-in page) and `frontend/public/favicon.svg` were
  designed for this project on 2026-12-09 from simple shapes: an open ring (the letter C and a steering-wheel rim), a
  fainter inner ring (the digital twin), a bright core (the driver) and a dot in the opening (the road ahead). It
  replaces the earlier placeholder "C". No trademark search has been done.
- **Illustrations:** all pictures in the interface are **original illustrations drawn for this prototype** (generated
  with a script from simple shapes; no photographs, no tracing, no logos, no text). They are in
  `frontend/src/assets/illustrations/`: a generic futuristic EV (`ev-hero.svg`), two abstract road-map grids
  (`map-card.svg`, `map-spatial.svg`), an abstract faceless driver hologram, a twin-data backdrop and a neutral avatar. Each
  is a separate file and can be replaced without code changes beyond its import. They replace the Google-hosted images of
  the Stitch export, whose licence was not established (one of them showed a Mercedes-Benz vehicle and another carried a
  third-party watermark). The illustrations were generated for this prototype; their ownership and licensing have not been
  separately verified, so this repository does not claim a licence for them (see "Licence").
- **Vehicle name:** the demo vehicle is called **CARA Demo EV** and is not based on any real vehicle. The profile shown in
  the interface is the generic **Demo Driver**; no real person is represented.
- **Fonts (self-hosted, open licences):** Geist and Space Grotesk (SIL Open Font License 1.1) and Material Symbols
  Outlined (Apache License 2.0), in `frontend/src/assets/fonts/`. The licence texts and provenance are in
  `frontend/public/licenses/` (also shipped in the build under `/licenses/`). The font files are the unmodified files
  distributed by the Google Fonts service; the licence texts come from each project's official repository.
- **Code licence:** the original CARA source code is under the MIT licence (root `LICENSE`). Third-party assets keep
  their own licences; see "Licence" below.

## Design reference

The interface was converted from a Google Stitch export (`cara_v4.2_digital_twin_cockpit.html`), which was the visual
source of truth for the layout and styling. **That original export is preserved unchanged on the author's machine but is
intentionally not published in this repository**: it contains personal sample data, links to third-party images whose
licences are not established, and runtime scripts loaded from CDNs. The on-screen wording and the Decision Engine rules
in this repository intentionally differ from it where the export made claims the prototype cannot support.

## Known advisories

None. On 2026-12-09 `react-router-dom` was upgraded from 6.30 to 7.18.7 (no patched 6.x release exists; the app uses
the v7 "library mode", which keeps the v6 API) and Vite from 5.4 to 6.4.6. `npm audit` then reported 0
vulnerabilities. Checked with a build, the unit tests and the headless-Edge end-to-end run (no console errors).

## Licence

The **original CARA source code** in this repository is released under the **MIT licence** (see `LICENSE`, copyright
2026 Pranav Raj).

The MIT licence does **not** extend to anything else, and **third-party assets retain their respective licences**:

- **Datasets** (not stored in this repository): each keeps its publisher's licence (US Government Works, Apache-2.0,
  CC BY 4.0, ODC-By 1.0, Open Government Licence v3.0). Sources, licences and required attributions are listed in
  `dataset/README.md`.

- **Illustrations** (`frontend/src/assets/illustrations/`): generated for this prototype. Their ownership and licensing
  have not been separately verified, so no licence is claimed for them here. Do not assume the MIT licence covers them.
- **Fonts:** Geist and Space Grotesk (SIL Open Font License 1.1) and Material Symbols Outlined (Apache License 2.0). The
  licence texts are in `frontend/public/licenses/` and must stay with the font files.
- **npm dependencies:** each package keeps the licence it is distributed under (see `frontend/package-lock.json` and the
  installed packages).
- **Names and branding:** the MIT licence grants no right to any trademark, product name or logo. The CARA logo and favicon
  were made for this prototype; no trademark search has been done.
