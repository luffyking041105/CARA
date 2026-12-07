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
from pathlib import Path

import httpx

log = logging.getLogger("cara.storage")
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
TABLE = "assessments"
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

    def save_assessment(self, snapshot: dict, *, is_demo: bool, driver_mode: str, api_version: str) -> str:
        """Insert one assessment; returns its id."""
        body = self.row(snapshot, is_demo=is_demo, driver_mode=driver_mode, api_version=api_version)
        r = self._request("POST", TABLE, extra_headers={"Prefer": "return=representation"},
                          params={"select": "id"}, json=body)
        return r.json()[0]["id"]

    def recent(self, limit: int = 20) -> list[dict]:
        r = self._request("GET", TABLE, params={"select": LIST_COLUMNS, "order": "created_at.desc",
                                                "limit": str(limit)})
        return r.json()

    def get(self, assessment_id: str) -> dict | None:
        r = self._request("GET", TABLE, params={"select": "*", "id": f"eq.{assessment_id}", "limit": "1"})
        rows = r.json()
        return rows[0] if rows else None
