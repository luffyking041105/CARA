"""Driver profile (name, vehicle, avatar photo, settings) and Journey Insights for the signed-in driver.

Avatar: the browser crops the chosen photo to a square and shrinks it to 256 x 256 before upload. The API still
checks everything itself: only PNG / JPEG / WebP, the bytes must really be that image type (magic bytes, not just
the label), and at most AVATAR_MAX_BYTES after decoding. SVG is refused (it can carry scripts).

Journey Insights are computed here from the driver's OWN stored assessments only. No values are invented: an empty
history gives an empty summary, and every number says how many assessments it is based on.
"""

from __future__ import annotations

import base64
import binascii
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import mean

from pydantic import BaseModel, ConfigDict, Field

AVATAR_MAX_BYTES = 280_000
_DATA_URL = re.compile(r"^data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=\s]+)$")
_MAGIC = {"image/png": (b"\x89PNG\r\n\x1a\n",), "image/jpeg": (b"\xff\xd8\xff",), "image/webp": (b"RIFF",)}
RECOMMENDATIONS = ("Emergency Alert", "Take Rest", "Slow Down", "Vehicle Service", "Safe Driving")


class ProfileSettings(BaseModel):
    """App settings saved with the profile. Unknown keys are refused, ranges are checked."""
    model_config = ConfigDict(extra="forbid")
    voice_replies: bool = Field(True, description="CARA speaks her replies out loud")
    voice_name: str | None = Field(None, max_length=120, description="Preferred browser voice; empty = automatic")
    voice_rate: float = Field(0.95, ge=0.6, le=1.4, description="Speaking speed (1 = browser default)")
    voice_pitch: float = Field(1.12, ge=0.6, le=1.6, description="Voice pitch (1 = browser default)")
    auto_save: bool = Field(True, description="Save CARA's assessments to my history")
    explain_default: bool = Field(True, description="Ask for the plain-language explanation by default")
    notify_min_priority: int = Field(4, ge=1, le=5, description="Notify for recommendations of this priority or more urgent")


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(None, max_length=60)
    vehicle_name: str | None = Field(None, max_length=60)
    settings: ProfileSettings | None = None


class AvatarIn(BaseModel):
    data_url: str = Field(..., max_length=400_000, description="data:image/(png|jpeg|webp);base64,...")


def check_avatar(data_url: str) -> str:
    """Return a clean data URL or raise ValueError with a message the driver can understand."""
    m = _DATA_URL.match(data_url.strip())
    if not m:
        raise ValueError("The photo must be a PNG, JPEG or WebP image.")
    mime, b64 = m.group(1), re.sub(r"\s+", "", m.group(2))
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("The photo could not be read (bad encoding).") from None
    if len(raw) > AVATAR_MAX_BYTES:
        raise ValueError(f"The photo is too large ({len(raw) // 1024} KB). The limit is {AVATAR_MAX_BYTES // 1024} KB.")
    if not raw.startswith(_MAGIC[mime]) or (mime == "image/webp" and raw[8:12] != b"WEBP"):
        raise ValueError("The file is not really a PNG, JPEG or WebP image.")
    return f"data:{mime};base64,{b64}"


def default_profile(user: dict) -> dict:
    return {"user_id": user["id"], "login_id": user["login_id"], "display_name": "", "vehicle_name": "",
            "avatar_data_url": None, "settings": ProfileSettings().model_dump(), "created_at": None, "updated_at": None}


def public_profile(row: dict | None, user: dict) -> dict:
    """The profile as the app sees it: defaults filled in, settings validated (old/unknown keys dropped)."""
    p = {**default_profile(user), **(row or {})}
    known = {k: v for k, v in (p.get("settings") or {}).items() if k in ProfileSettings.model_fields}
    try:
        p["settings"] = ProfileSettings(**known).model_dump()
    except ValueError:
        p["settings"] = ProfileSettings().model_dump()
    p["login_id"] = user["login_id"]
    p["account_created_at"] = user.get("created_at")
    p["stored"] = row is not None
    return p


# ---------------------------------------------------------------- Journey Insights
def _r1(x):
    return None if x is None else round(float(x), 1)


def _component_health(components: dict | None) -> dict:
    out = {}
    for name, c in (components or {}).items():
        h = c.get("health") if isinstance(c, dict) else None
        if isinstance(h, (int, float)):
            out[name] = float(h)
    return out


def insights(rows: list[dict], days: int, now: datetime | None = None) -> dict:
    """Summary of the driver's stored assessments in the last `days` days (rows are oldest first)."""
    now = now or datetime.now(timezone.utc)
    n = len(rows)
    base = {"days": days, "since": (now - timedelta(days=days)).isoformat(), "count": n,
            "basis": "the signed-in driver's own stored assessments; random test scenarios are flagged as demo"}
    if n == 0:
        return {**base, "recommendations": {r: 0 for r in RECOMMENDATIONS}, "moods": {}, "weather": {},
                "daily": [], "points": [], "components": {}, "vhs": None, "ers": None, "demo_count": 0, "latest": None,
                "most_urgent": None}

    vhs = [float(r["vhs"]) for r in rows]
    ers = [float(r["ers"]) for r in rows]
    recs = Counter(r["recommendation"] for r in rows)
    daily: dict[str, list[dict]] = {}
    for r in rows:
        daily.setdefault(r["created_at"][:10], []).append(r)
    comp_vals: dict[str, list[float]] = {}
    for r in rows:
        for k, v in _component_health(r.get("components")).items():
            comp_vals.setdefault(k, []).append(v)
    first_half, second_half = vhs[: max(1, n // 2)], vhs[n // 2:]
    urgent = min(rows, key=lambda r: (r["priority"], r["created_at"]))
    return {
        **base,
        "demo_count": sum(1 for r in rows if r.get("is_demo")),
        "recommendations": {k: recs.get(k, 0) for k in RECOMMENDATIONS},
        "moods": dict(Counter(r["reported_mood"] for r in rows).most_common()),
        "weather": dict(Counter(r.get("env_weather") for r in rows if r.get("env_weather")).most_common()),
        "vhs": {"mean": _r1(mean(vhs)), "min": _r1(min(vhs)), "max": _r1(max(vhs)), "latest": _r1(vhs[-1]),
                "change_halves": _r1(mean(second_half) - mean(first_half)) if n >= 4 else None},
        "ers": {"mean": _r1(mean(ers)), "min": _r1(min(ers)), "max": _r1(max(ers)), "latest": _r1(ers[-1]),
                "high_risk_share": round(sum(e >= 60 for e in ers) / n, 3)},
        "components": {k: {"mean": _r1(mean(v)), "min": _r1(min(v)), "n": len(v)} for k, v in sorted(comp_vals.items())},
        "daily": [{"date": d, "count": len(rs), "vhs_mean": _r1(mean(float(x["vhs"]) for x in rs)),
                   "ers_mean": _r1(mean(float(x["ers"]) for x in rs)),
                   "most_urgent_priority": min(x["priority"] for x in rs)} for d, rs in sorted(daily.items())],
        # every assessment (newest 300 at most) for the trend charts
        "points": [{"created_at": r["created_at"], "vhs": _r1(r["vhs"]), "ers": _r1(r["ers"]),
                    "priority": r["priority"], "recommendation": r["recommendation"], "is_demo": r.get("is_demo")}
                   for r in rows[-300:]],
        "latest": {k: rows[-1].get(k) for k in ("id", "created_at", "priority", "recommendation", "vhs", "ers")},
        "most_urgent": {k: urgent.get(k) for k in ("id", "created_at", "priority", "recommendation", "vhs", "ers")},
    }
