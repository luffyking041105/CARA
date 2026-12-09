"""Supabase storage for CARA assessments (table public.assessments, see supabase/migrations/).

Configuration, SERVER SIDE ONLY (environment variables, or backend/.env which git ignores):
  SUPABASE_URL          https://<project-ref>.supabase.co
  SUPABASE_SECRET_KEY   the project's secret key (sb_secret_...) or legacy service_role key.
                        It bypasses row-level security, so it must never reach frontend code, logs or git.
If either is missing, storage is simply disabled: assessments still work and report "stored": false.

Uses Supabase's REST API (PostgREST) over HTTPS with httpx; no extra dependency.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx

log = logging.getLogger("cara.storage")
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
TABLE = "assessments"
PROFILES = "driver_profiles"
LIST_COLUMNS = ("id,created_at,is_demo,driver_mode,priority,recommendation,vhs,ers,reported_mood,wellness_class,"
                "api_version")


def load_env_file(path: Path = ENV_FILE) -> None:
    """Minimal .env reader: KEY=VALUE lines; real environment variables take precedence."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class StorageError(RuntimeError):
    pass


class SupabaseStore:
    def __init__(self, url: str | None, key: str | None, client: httpx.Client | None = None):
        self.url = (url or "").rstrip("/")
        self._key = key or ""
        self.enabled = bool(self.url and self._key)
        self._client = client or (httpx.Client(timeout=10.0) if self.enabled else None)
        if self.enabled and not self.url.startswith("https://") and not self.url.startswith("http://127.0.0.1"):
            raise ValueError("SUPABASE_URL must be an https:// URL")

    @classmethod
    def from_env(cls) -> "SupabaseStore":
        load_env_file()
        return cls(os.environ.get("SUPABASE_URL"),
                   os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY"))

    def _headers(self) -> dict:
        h = {"apikey": self._key, "Content-Type": "application/json"}
        if self._key.startswith("eyJ"):            # legacy JWT keys also go in Authorization
            h["Authorization"] = f"Bearer {self._key}"
        return h

    def _request(self, method: str, path: str, extra_headers: dict | None = None, **kw) -> httpx.Response:
        if not self.enabled:
            raise StorageError("storage not configured (set SUPABASE_URL and SUPABASE_SECRET_KEY)")
        try:
            r = self._client.request(method, f"{self.url}/rest/v1/{path}",
                                     headers={**self._headers(), **(extra_headers or {})}, **kw)
        except httpx.HTTPError as e:
            raise StorageError(f"could not reach Supabase: {type(e).__name__}") from None
        if r.status_code >= 400:
            # PostgREST error bodies contain the database message, never the key
            raise StorageError(f"Supabase returned {r.status_code}: {r.text[:300]}")
        return r

    @staticmethod
    def row(snapshot: dict, *, is_demo: bool, driver_mode: str, api_version: str) -> dict:
        d, wm = snapshot["decision"], snapshot["driver"].get("wellness_model")
        return {"snapshot_schema": snapshot["schema"], "api_version": api_version, "is_demo": is_demo,
                "driver_mode": driver_mode, "priority": d["priority"], "recommendation": d["recommendation"],
                "vhs": snapshot["vehicle"]["vhs"], "ers": snapshot["environment"]["ers"],
                "reported_mood": snapshot["driver"]["reported_mood"],
                "wellness_class": wm["wellness_class"] if wm else None,
                "explanation_facts": snapshot["explanation_facts"], "snapshot": snapshot}

    def save_assessment(self, snapshot: dict, *, is_demo: bool, driver_mode: str, api_version: str,
                        user_id: str | None = None) -> str:
        """Insert one assessment; returns its id. `user_id` links it to the signed-in driver."""
        body = self.row(snapshot, is_demo=is_demo, driver_mode=driver_mode, api_version=api_version)
        if user_id:
            body["user_id"] = user_id
        r = self._request("POST", TABLE, extra_headers={"Prefer": "return=representation"},
                          params={"select": "id"}, json=body)
        return r.json()[0]["id"]

    @staticmethod
    def _owner(params: dict, user_id: str | None) -> dict:
        # Signed-in drivers see only their own rows; without a user, only rows that belong to nobody.
        params["user_id"] = f"eq.{user_id}" if user_id else "is.null"
        return params

    def recent(self, limit: int = 20, user_id: str | None = None) -> list[dict]:
        r = self._request("GET", TABLE, params=self._owner({"select": LIST_COLUMNS, "order": "created_at.desc",
                                                            "limit": str(limit)}, user_id))
        return r.json()

    def get(self, assessment_id: str, user_id: str | None = None) -> dict | None:
        r = self._request("GET", TABLE, params=self._owner({"select": "*", "id": f"eq.{assessment_id}",
                                                            "limit": "1"}, user_id))
        rows = r.json()
        return rows[0] if rows else None

    def delete_assessments(self, user_id: str) -> int:
        """Delete every stored assessment of one driver (Settings -> clear my history). Returns how many."""
        r = self._request("DELETE", TABLE, extra_headers={"Prefer": "return=representation"},
                          params={"user_id": f"eq.{user_id}", "select": "id"})
        return len(r.json())

    def insight_rows(self, user_id: str, since_iso: str, limit: int = 1000) -> list[dict]:
        """Summary columns plus the few snapshot fields Journey Insights needs, oldest first."""
        cols = (LIST_COLUMNS + ",components:snapshot->vehicle->components,"
                "env_weather:snapshot->environment->weather,env_road:snapshot->environment->road")
        r = self._request("GET", TABLE, params={"select": cols, "user_id": f"eq.{user_id}",
                                                "created_at": f"gte.{since_iso}", "order": "created_at.asc",
                                                "limit": str(limit)})
        return r.json()

    # ------------------------------------------------------------ driver profiles
    def get_profile(self, user_id: str) -> dict | None:
        r = self._request("GET", PROFILES, params={"select": "*", "user_id": f"eq.{user_id}", "limit": "1"})
        rows = r.json()
        return rows[0] if rows else None

    def upsert_profile(self, user_id: str, fields: dict) -> dict:
        """Create or update the driver's profile row; returns the stored row."""
        body = {"user_id": user_id, **fields, "updated_at": datetime.now(timezone.utc).isoformat()}
        r = self._request("POST", PROFILES, params={"on_conflict": "user_id", "select": "*"},
                          extra_headers={"Prefer": "resolution=merge-duplicates,return=representation"}, json=body)
        return r.json()[0]
