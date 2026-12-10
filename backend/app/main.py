"""CARA API (FastAPI). A thin web layer over cara_core: every safety recommendation still comes from the
deterministic Table II decision engine, never from an ML model or an LLM. CARA is advisory only.

Run from the repository root:
    uvicorn app.main:app --app-dir backend --reload          # http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from typing import Literal
from uuid import UUID

from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from cara_core import CaraAggregator, DriverTwin, EnvironmentTwin, VehicleTwin, driver_from_state, evaluate_decision
from cara_core import demo_scenarios as demo
from cara_core.environment_twin import EnvironmentObservation
from cara_core.model_store import ModelNotAvailable
from cara_core.driver_twin import DriverObservation
from cara_core.vehicle_twin import VehicleObservation
from cara_core.random_scenario import random_scenario

from . import schemas as s
from . import services, settings
from . import profiles
from .auth import AuthError, RateLimiter, SupabaseAuth
from .conversation import Conversation, first_name
from .explainer import Explainer
from .storage import StorageError, SupabaseStore, load_env_file
from .youtube import YouTubeError, YouTubeSearch
from .youtube_account import GoogleYouTubeAccount, result_page

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cara.api")

DISCLAIMER = ("CARA is an advisory research prototype. Recommendations come from deterministic rules (draft Table II) "
              "whose thresholds are design choices not validated on real driving. Wellness and stress outputs are "
              "not a medical or psychological diagnosis.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    app.state.store = SupabaseStore.from_env()
    load_env_file()
    app.state.auth = SupabaseAuth(os.environ.get("SUPABASE_URL"),
                                  os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY"))
    app.state.explainer = Explainer.from_env()
    app.state.youtube = YouTubeSearch(os.environ.get("YOUTUBE_API_KEY"))
    app.state.google = GoogleYouTubeAccount.from_env()
    app.state.conversation = Conversation.from_env()
    log.info("storage: %s", "Supabase configured" if app.state.store.enabled else "disabled (no SUPABASE_URL / key)")
    if settings.PRELOAD_MODELS:
        services.preload_models()
    yield


app = FastAPI(title="CARA API", version=settings.API_VERSION, lifespan=lifespan,
              description="Digital twins (vehicle, driver, environment) and the deterministic CARA decision engine. "
                          + DISCLAIMER)
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Content-Type", "Authorization"])


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(ModelNotAvailable)
async def model_missing(_: Request, exc: ModelNotAvailable):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(AuthError)
async def auth_error(_: Request, exc: AuthError):
    headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)}, headers=headers)


# ---------------------------------------------------------------- who is calling
def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def optional_user(authorization: str | None = Header(None)) -> dict | None:
    """The signed-in driver, or None for anonymous calls. A token that is sent but not valid is an error (401), so
    an expired session is noticed instead of silently saving assessments without an owner."""
    token = _bearer(authorization)
    return app.state.auth.user(token) if token else None


def current_user(authorization: str | None = Header(None)) -> dict:
    """The signed-in driver; 401 without a valid token."""
    return app.state.auth.user(_bearer(authorization) or "")


def ok(result: dict) -> dict:
    return services.jsonable({**result, "disclaimer": DISCLAIMER})


def store_snapshot(snapshot: dict, *, store: bool, is_demo: bool, driver_mode: str, user: dict | None = None) -> dict:
    """Save to Supabase when asked. A storage failure never changes or blocks the assessment itself."""
    if not store:
        return {"stored": False, "reason": "not requested (use store=true)"}
    if not app.state.store.enabled:
        return {"stored": False, "reason": "storage not configured on the server"}
    try:
        sid = app.state.store.save_assessment(services.jsonable(snapshot), is_demo=is_demo, driver_mode=driver_mode,
                                              api_version=settings.API_VERSION, user_id=user["id"] if user else None)
        return {"stored": True, "id": sid, "owner": user["login_id"] if user else None}
    except StorageError as e:
        log.warning("storage failed: %s", e)
        return {"stored": False, "reason": str(e)}


def add_explanation(snapshot: dict, explain: bool) -> None:
    """The LLM sees only explanation_facts and can only re-word; the decision is never changed here."""
    if explain:
        snapshot["explanation"] = app.state.explainer.explain(services.jsonable(snapshot["explanation_facts"]))


@app.post("/explain", tags=["decision"])
def explain_facts(body: s.ExplainIn):
    """Explain an existing decision from its `explanation_facts` (e.g. from a stored assessment). The
    recommendation must be one of the five Table II outcomes; the text is checked before it is returned."""
    return ok({"explanation": app.state.explainer.explain(body.model_dump())})


# ---------------------------------------------------------------- service
@app.get("/", tags=["service"])
def root(state: str | None = Query(None, max_length=200), code: str | None = Query(None, max_length=2000),
         error: str | None = Query(None, max_length=200)):
    """Service info. Also where Google's sign-in window comes back to (Google allows only this laptop's root
    address for desktop apps): with `state`, it finishes "Sign in with Google" for the YouTube app."""
    if state is None:
        return {"service": "CARA API", "version": settings.API_VERSION, "docs": "/docs", "health": "/health"}
    if error or not code:
        msg = "You cancelled the sign-in." if error == "access_denied" else f"Google did not sign you in ({error or 'no code'})."
        return HTMLResponse(result_page(False, msg), status_code=400)
    try:
        account = app.state.google.finish(state, code)
    except YouTubeError as e:
        return HTMLResponse(result_page(False, str(e)), status_code=e.status)
    return HTMLResponse(result_page(True, f"CARA can now show {account['title']}'s subscriptions, playlists and liked videos."))


@app.get("/health", tags=["service"])
def health():
    loaded = [k for k, v in services.STATUS.items() if v.get("loaded")]
    missing = {k: v["error"] for k, v in services.STATUS.items() if not v.get("loaded")}
    return {"status": "ok" if not missing else "degraded", "version": settings.API_VERSION,
            "models_loaded": loaded, "models_unavailable": missing,
            "preloaded": settings.PRELOAD_MODELS, "storage_configured": app.state.store.enabled,
            "llm": app.state.explainer.status()}


@app.get("/models", tags=["service"])
def models():
    """All trained models with their data label and inputs. Results and limitations: ml/MODEL_REGISTRY.md."""
    return services.jsonable(services.model_catalogue())


# ---------------------------------------------------------------- twins
@app.post("/environment/ers", tags=["twins"])
def environment_ers(body: s.EnvironmentIn):
    """Environmental Risk Score (draft Eq. 2): a deterministic weighted score, not a trained model."""
    return ok(EnvironmentTwin().assess(services.environment_obs(body)))


@app.post("/vehicle/assess", tags=["twins"])
def vehicle_assess(body: s.VehicleIn):
    """Component health (models or direct values) and the Vehicle Health Score (draft Eq. 1)."""
    return ok(VehicleTwin().assess(services.vehicle_obs(body)))


@app.post("/driver/assess", tags=["twins"])
def driver_assess(body: s.DriverIn, mode: s.DriverMode = "reported+model"):
    """Driver condition from the reported mood and, in mode reported+model, the wellness model M11."""
    return ok(DriverTwin(mode).assess(services.driver_obs(body)))


# ---------------------------------------------------------------- decision
@app.post("/decision", tags=["decision"])
def decision(body: s.DecisionIn):
    """Table II rules on direct inputs: identical to the frontend Decision Engine sandbox."""
    return ok(evaluate_decision(dict(body.components), driver_from_state(body.driver_state), body.ers))


@app.post("/assess", tags=["decision"])
def assess(body: s.AssessIn, store: bool = Query(False, description="Save the snapshot to Supabase"),
           explain: bool = Query(False, description="Add a plain-language explanation (Llama 3, checked)"),
           user: dict | None = Depends(optional_user)):
    """Full CARA assessment: all three twins, then the decision engine. Returns one snapshot, including the
    `explanation_facts` that the LLM layer will receive (it may only explain, never change, the recommendation)."""
    snapshot = CaraAggregator(body.driver_mode).assess(services.vehicle_obs(body.vehicle),
                                                       services.driver_obs(body.driver),
                                                       services.environment_obs(body.environment))
    add_explanation(snapshot, explain)
    snapshot["storage"] = store_snapshot(snapshot, store=store, is_demo=False, driver_mode=body.driver_mode, user=user)
    return ok(snapshot)


# ---------------------------------------------------------------- demo (real public data, labelled)
@app.get("/demo/options", tags=["demo"])
def demo_options():
    """Valid identifiers for the demo endpoint."""
    return {"engine_ids_example": demo.engine_ids()[:20], "engine_count": len(demo.engine_ids()),
            "battery_cells": demo.battery_cells(), "wear_vehicle_ids_example": demo.wear_vehicle_ids()[:20],
            "trips": 4}


def build_demo_snapshot(*, engine_id, battery_cell, battery_check, wear_vehicle, wear_snapshot, trip, reported_mood,
                        reported_fatigue, hour_of_day, continuous_driving_min, sleep_hours, weather, road,
                        traffic_density, visibility_km, driver_mode) -> dict:
    engine, eng_truth = demo.engine_demo(engine_id)
    feats, history, bat_truth = demo.battery_demo(battery_cell, battery_check)
    profile, brakes, tyres, wear_truth = demo.wear_demo(wear_vehicle, wear_snapshot)
    trip_samples, trip_label = demo.vehicle_trip_demo(trip)
    vehicle = VehicleObservation(profile=profile, battery=feats, engine=engine, brakes=brakes, tires=tyres,
                                 battery_history=history)
    driver = DriverObservation(reported_mood=reported_mood, reported_fatigue=reported_fatigue, hour_of_day=hour_of_day,
                               continuous_driving_min=continuous_driving_min, sleep_hours=sleep_hours,
                               trip_samples=trip_samples)
    env = EnvironmentObservation(weather, road, visibility_km, traffic_density=traffic_density,
                                 source="demo: chosen in the request")
    snapshot = CaraAggregator(driver_mode).assess(vehicle, driver, env)
    snapshot["demo"] = {"engine": eng_truth, "battery": bat_truth, "brakes_and_tires": wear_truth, "trip": trip_label,
                        "driver_inputs": "chosen in the request (self-reported values)"}
    return snapshot


@app.get("/demo/random", tags=["demo"])
def demo_random(
        seed: int | None = Query(None, ge=1, description="Repeat a scenario exactly; omit for a new random one"),
        reported_mood: s.Mood | None = Query(None, description="Override the random mood with the driver's own report"),
        driver_mode: Literal["reported", "reported+model"] = "reported+model",
        store: bool = Query(False, description="Save the snapshot to Supabase (flagged is_demo)"),
        explain: bool = Query(False, description="Add a plain-language explanation (Llama 3, checked)"),
        user: dict | None = Depends(optional_user)):
    """A RANDOM TEST SCENARIO for demonstrations: real/proxy/synthetic vehicle records picked at random from the models'
    datasets, with randomly generated (simulated) driver self-reports and environment. The same seed gives the same
    scenario. `reported_mood` replaces the random mood when the driver has said how they feel."""
    sc = random_scenario(seed)
    params = dict(sc["params"])
    if reported_mood is not None:
        params["reported_mood"] = reported_mood
        sc["mood_source"] = "reported by the driver in the conversation"
    else:
        sc["mood_source"] = "random (simulated)"
    snapshot = build_demo_snapshot(**params, driver_mode=driver_mode)
    snapshot["demo"]["driver_inputs"] = "randomly generated (simulated)" + (
        "; mood reported by the driver" if reported_mood else "")
    snapshot["environment"]["source"] = "random test scenario (simulated)"
    snapshot["scenario"] = {**sc, "params": params}
    add_explanation(snapshot, explain)
    snapshot["storage"] = store_snapshot(snapshot, store=store, is_demo=True, driver_mode=driver_mode, user=user)
    return ok(snapshot)


def driver_first_name(user: dict | None) -> str | None:
    """First name from the signed-in driver's own profile (display name), or None. Never from the request body."""
    if not user or not app.state.store.enabled:
        return None
    try:
        row = app.state.store.get_profile(user["id"])
    except StorageError as e:
        log.warning("profile not read for chat: %s", e)
        return None
    return first_name((row or {}).get("display_name"))


@app.post("/chat", tags=["conversation"])
def chat(body: s.ChatIn, user: dict | None = Depends(optional_user)):
    """CARA's friendly conversation, grounded in the current assessment's `explanation_facts`. The safety advice is
    never changed here: every LLM reply is checked, emergencies and self-reported moods are handled by fixed rules.
    mode=briefing gives the opening summary of a new assessment. For a signed-in driver CARA knows their first name
    (from their profile) and uses it only where it fits naturally."""
    facts = body.facts.model_dump() if body.facts else None
    conv = app.state.conversation
    name = driver_first_name(user)
    if body.mode == "briefing":
        return conv.briefing(facts, name)
    return conv.chat([m.model_dump() for m in body.messages], facts, name)


@app.get("/demo/snapshot", tags=["demo"])
def demo_snapshot(
        engine_id: str = Query("FD001_031", description="NASA C-MAPSS test engine, e.g. FD001_031"),
        battery_cell: str = Query("RW3"), battery_check: int = Query(20, ge=3),
        wear_vehicle: int = Query(10), wear_snapshot: int = Query(20, ge=0),
        trip: int = Query(0, ge=0, le=3, description="Recorded VED trip used for driving behaviour"),
        reported_mood: s.Mood = "Normal", reported_fatigue: float = Query(30, ge=0, le=100),
        hour_of_day: float = Query(14.0, ge=0, lt=24), continuous_driving_min: float = Query(45, ge=0),
        sleep_hours: float | None = Query(None, ge=0, le=24),
        weather: s.Weather = "Rain", road: s.Road = "Wet", traffic_density: float = Query(0.42, ge=0, le=1),
        visibility_km: float = Query(7.5, ge=0),
        driver_mode: Literal["reported", "reported+model"] = "reported+model",
        store: bool = Query(False, description="Save the snapshot to Supabase (flagged is_demo)"),
        explain: bool = Query(False, description="Add a plain-language explanation (Llama 3, checked)"),
        user: dict | None = Depends(optional_user)):
    """End-to-end demonstration on REAL public records (NASA engine and battery cell, a recorded VED trip) and the
    labelled SYNTHETIC wear dataset. Every part says what it is; true values are included for comparison."""
    snapshot = build_demo_snapshot(
        engine_id=engine_id, battery_cell=battery_cell, battery_check=battery_check, wear_vehicle=wear_vehicle,
        wear_snapshot=wear_snapshot, trip=trip, reported_mood=reported_mood, reported_fatigue=reported_fatigue,
        hour_of_day=hour_of_day, continuous_driving_min=continuous_driving_min, sleep_hours=sleep_hours,
        weather=weather, road=road, traffic_density=traffic_density, visibility_km=visibility_km,
        driver_mode=driver_mode)
    add_explanation(snapshot, explain)
    snapshot["storage"] = store_snapshot(snapshot, store=store, is_demo=True, driver_mode=driver_mode, user=user)
    return ok(snapshot)


# ---------------------------------------------------------------- stored history (Supabase)
def _store_or_503() -> SupabaseStore:
    if not app.state.store.enabled:
        raise HTTPException(503, "storage not configured on the server (SUPABASE_URL / SUPABASE_SECRET_KEY)")
    return app.state.store


@app.get("/assessments", tags=["history"])
def list_assessments(limit: int = Query(20, ge=1, le=100), user: dict = Depends(current_user)):
    """The signed-in driver's most recent stored assessments (summary columns)."""
    try:
        return _store_or_503().recent(limit, user_id=user["id"])
    except StorageError as e:
        raise HTTPException(502, str(e)) from None


@app.delete("/assessments", tags=["history"])
def clear_assessments(user: dict = Depends(current_user)):
    """Delete ALL of the signed-in driver's stored assessments (Settings -> clear my history)."""
    try:
        return {"deleted": _store_or_503().delete_assessments(user["id"])}
    except StorageError as e:
        raise HTTPException(502, str(e)) from None


@app.get("/assessments/{assessment_id}", tags=["history"])
def get_assessment(assessment_id: UUID, user: dict = Depends(current_user)):
    """One of the signed-in driver's stored assessments, with its full snapshot."""
    try:
        row = _store_or_503().get(str(assessment_id), user_id=user["id"])
    except StorageError as e:
        raise HTTPException(502, str(e)) from None
    if row is None:
        raise HTTPException(404, "assessment not found")
    return row


@app.get("/insights", tags=["history"])
def journey_insights(days: int = Query(30, ge=1, le=365), user: dict = Depends(current_user)):
    """Journey Insights: a summary of the signed-in driver's own stored assessments over the last `days` days.
    Computed from stored rows only; an empty history gives an empty summary, never invented values."""
    now = datetime.now(timezone.utc)
    try:
        rows = _store_or_503().insight_rows(user["id"], (now - timedelta(days=days)).isoformat())
    except StorageError as e:
        raise HTTPException(502, str(e)) from None
    return services.jsonable(profiles.insights(rows, days, now))


# ---------------------------------------------------------------- sign-in and profile
@app.post("/auth/login", tags=["account"])
def login(body: s.LoginIn):
    """Sign in with a login ID and password (checked by Supabase Auth). Returns the session tokens."""
    return app.state.auth.login(body.login_id, body.password)


SIGNUP_LIMIT = RateLimiter(limit=5, window_s=600)        # new accounts per client address per 10 minutes


@app.post("/auth/register", tags=["account"], status_code=201)
def register(body: s.RegisterIn, request: Request):
    """Create a new driver account (login ID + password, no e-mail verification) and sign it in."""
    if not SIGNUP_LIMIT.hit(request.client.host if request.client else "unknown"):
        raise AuthError("Too many new accounts from this device. Wait a few minutes and try again.", 429)
    session = app.state.auth.register(body.login_id, body.password)
    user = session["user"]
    if app.state.store.enabled:
        name = " ".join((body.display_name or "").split())
        try:
            app.state.store.upsert_profile(user["id"], {"login_id": user["login_id"], "display_name": name})
        except StorageError as e:
            log.warning("profile for new account not saved: %s", e)   # the account works; the profile can be saved later
    return session


PASSWORD_LIMIT = RateLimiter(limit=5, window_s=600)      # password-change attempts per driver per 10 minutes


@app.post("/me/password", tags=["account"])
def change_password(body: s.ChangePasswordIn, user: dict = Depends(current_user)):
    """Change the signed-in driver's password (the current one is checked first). Returns a fresh session."""
    if not PASSWORD_LIMIT.hit(user["id"]):
        raise AuthError("Too many attempts. Wait a few minutes and try again.", 429)
    return app.state.auth.change_password(user, body.current_password, body.new_password)


# ---------------------------------------------------------------- apps (YouTube, Music)
YOUTUBE_LIMIT = RateLimiter(limit=60, window_s=600)       # searches per driver per 10 minutes (protects the quota)


@app.get("/apps/youtube/status", tags=["apps"])
def youtube_status(user: dict = Depends(current_user)):
    """Whether YouTube search is set up on this server (a key in backend/.env)."""
    yt = getattr(app.state, "youtube", None)
    return {"search_enabled": bool(yt and yt.enabled)}


@app.get("/apps/youtube/search", tags=["apps"])
def youtube_search(q: str = Query(..., min_length=1, max_length=120),
                   kind: Literal["video", "music"] = "video",
                   limit: int = Query(8, ge=1, le=15),
                   user: dict = Depends(current_user)):
    """Search YouTube (official Data API; embeddable videos only; `music` = YouTube's Music category).
    Playback happens in the browser with YouTube's own player."""
    if not YOUTUBE_LIMIT.hit(user["id"]):
        raise HTTPException(429, "Too many searches. Wait a few minutes.")
    try:
        if kind == "video":     # the YouTube app: videos (no Shorts) and matching channels
            page = app.state.youtube.search_page(q, limit=max(limit, 12))
            return {"query": q, "kind": kind, "items": page["items"], "channels": page["channels"]}
        items = app.state.youtube.search(q, kind=kind, limit=limit)
    except YouTubeError as e:
        raise HTTPException(e.status, str(e)) from None
    return {"query": q, "kind": kind, "items": items, "channels": []}


@app.get("/apps/youtube/home", tags=["apps"])
def youtube_home(user: dict = Depends(current_user)):
    """The YouTube app's home: most popular videos and music in the driver's country (YOUTUBE_REGION, default IN).
    YouTube's personalised home page is not available to other apps."""
    try:
        return app.state.youtube.home(os.environ.get("YOUTUBE_REGION", "IN").upper()[:2])
    except YouTubeError as e:
        raise HTTPException(e.status, str(e)) from None


@app.get("/apps/youtube/channel", tags=["apps"])
def youtube_channel(q: str | None = Query(None, max_length=120),
                    id: str | None = Query(None, max_length=64, pattern=r"^UC[A-Za-z0-9_-]{10,40}$"),
                    user: dict = Depends(current_user)):
    """A channel's page and latest playable videos, by name (`q`, e.g. "T-Series") or by channel id."""
    if not YOUTUBE_LIMIT.hit(user["id"]):
        raise HTTPException(429, "Too many searches. Wait a few minutes.")
    try:
        return app.state.youtube.channel(query=q, channel_id=id)
    except YouTubeError as e:
        raise HTTPException(e.status, str(e)) from None


# ---- "My YouTube": Google sign-in (read-only), per CARA driver; tokens stay on this laptop (app/youtube_account.py)
@app.get("/apps/youtube/account", tags=["apps"])
def youtube_account(user: dict = Depends(current_user)):
    """Is Google sign-in set up on this server, and is this driver signed in (which YouTube account)?"""
    return app.state.google.status(user["id"])


@app.post("/apps/youtube/account/connect", tags=["apps"])
def youtube_connect(user: dict = Depends(current_user)):
    """Start "Sign in with Google": the address of Google's own sign-in page (open it in a new window)."""
    try:
        return {"url": app.state.google.start(user["id"])}
    except YouTubeError as e:
        raise HTTPException(e.status, str(e)) from None


@app.delete("/apps/youtube/account", tags=["apps"])
def youtube_disconnect(user: dict = Depends(current_user)):
    """Sign out of YouTube: revoke CARA's access at Google and delete it from this laptop."""
    app.state.google.disconnect(user["id"])
    return {"connected": False}


@app.get("/apps/youtube/mine/{what}", tags=["apps"])
def youtube_mine(what: Literal["subscriptions", "playlists", "liked", "playlist"],
                 id: str | None = Query(None, max_length=64, pattern=r"^[A-Za-z0-9_-]{2,64}$"),
                 user: dict = Depends(current_user)):
    """The signed-in driver's subscriptions (channels), playlists, liked videos, or one playlist's videos (`id`)."""
    g = app.state.google
    try:
        if what == "subscriptions":
            return {"channels": g.subscriptions(user["id"])}
        if what == "playlists":
            return {"playlists": g.playlists(user["id"])}
        if what == "liked":
            return {"items": g.liked(user["id"])}
        if not id:
            raise HTTPException(422, "Which playlist? (id)")
        return {"items": g.playlist(user["id"], id)}
    except YouTubeError as e:
        raise HTTPException(e.status, str(e)) from None


@app.post("/auth/refresh", tags=["account"])
def refresh(body: s.RefreshIn):
    """Exchange a refresh token for a new session (access tokens last one hour)."""
    return app.state.auth.refresh(body.refresh_token)


@app.post("/auth/logout", tags=["account"])
def logout(authorization: str | None = Header(None)):
    """End the session on the server (the refresh token stops working)."""
    token = _bearer(authorization)
    if token:
        app.state.auth.logout(token)
    return {"signed_out": True}


def _profile_row(user: dict) -> dict | None:
    store = app.state.store
    if not store.enabled:
        return None
    try:
        return store.get_profile(user["id"])
    except StorageError as e:
        raise HTTPException(502, str(e)) from None


@app.get("/me", tags=["account"])
def me(user: dict = Depends(current_user)):
    """The signed-in driver's profile (defaults until something is saved)."""
    return profiles.public_profile(_profile_row(user), user)


def _save_profile(user: dict, fields: dict) -> dict:
    store = _store_or_503()
    try:
        row = store.upsert_profile(user["id"], {"login_id": user["login_id"], **fields})
    except StorageError as e:
        raise HTTPException(502, str(e)) from None
    return profiles.public_profile(row, user)


@app.put("/me", tags=["account"])
def update_me(body: profiles.ProfileUpdate, user: dict = Depends(current_user)):
    """Change display name, vehicle name and/or settings. Fields left out stay as they are."""
    fields = body.model_dump(exclude_none=True)
    for k in ("display_name", "vehicle_name"):
        if k in fields:
            fields[k] = " ".join(fields[k].split())        # trim and collapse spaces
    return _save_profile(user, fields)


@app.put("/me/avatar", tags=["account"])
def update_avatar(body: profiles.AvatarIn, user: dict = Depends(current_user)):
    """Upload the driver's avatar photo (PNG / JPEG / WebP data URL, checked here, at most 280 KB)."""
    return _save_profile(user, {"avatar_data_url": profiles.check_avatar(body.data_url)})


@app.delete("/me/avatar", tags=["account"])
def delete_avatar(user: dict = Depends(current_user)):
    """Remove the avatar photo (the app shows the neutral illustration again)."""
    return _save_profile(user, {"avatar_data_url": None})
