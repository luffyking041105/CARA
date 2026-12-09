"""Sign-in for CARA drivers, through Supabase Auth (passwords are hashed and checked by Supabase, never by CARA).

The browser never talks to Supabase. It sends a login ID and password to this API; the API asks Supabase Auth for a
session and returns the access token. Later requests carry that token (`Authorization: Bearer ...`) and the API asks
Supabase who it belongs to.

Login IDs: drivers sign in with a short ID such as `testdriver`. Supabase Auth needs an e-mail address, so the ID is
mapped to `<id>@cara.test` (`.test` is a reserved domain: no mail can ever be sent there). Test accounts are created
with `python backend/scripts/create_test_user.py`, already confirmed, so no e-mail verification is involved. This is a
research-prototype choice, documented as such: there is no public sign-up, password reset or e-mail verification.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time

import httpx

LOGIN_DOMAIN = "cara.test"
LOGIN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
TOKEN_CACHE_S = 60          # how long a verified token is trusted before Supabase is asked again


class AuthError(RuntimeError):
    """A sign-in problem the driver can be told about (status 401) or a service problem (status 502/503)."""

    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.status = status


def login_email(login_id: str) -> str:
    """`testdriver` -> `testdriver@cara.test`. Raises AuthError for IDs that cannot be valid."""
    lid = (login_id or "").strip().lower()
    if not LOGIN_ID_RE.match(lid):
        raise AuthError("Login ID must be 3-32 characters: letters, digits, dot, dash or underscore.", 401)
    return f"{lid}@{LOGIN_DOMAIN}"


def login_id_from_email(email: str | None) -> str:
    email = email or ""
    return email[: -len(LOGIN_DOMAIN) - 1] if email.endswith("@" + LOGIN_DOMAIN) else email


class SupabaseAuth:
    def __init__(self, url: str | None, key: str | None, client: httpx.Client | None = None):
        self.url = (url or "").rstrip("/")
        self._key = key or ""
        self.enabled = bool(self.url and self._key)
        self._client = client or (httpx.Client(timeout=10.0) if self.enabled else None)
        self._cache: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()

    def _require(self) -> None:
        if not self.enabled:
            raise AuthError("Sign-in is not configured on the server (SUPABASE_URL / SUPABASE_SECRET_KEY).", 503)

    def _post(self, path: str, *, json: dict | None = None, token: str | None = None,
              params: dict | None = None) -> httpx.Response:
        headers = {"apikey": self._key, "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            return self._client.post(f"{self.url}/auth/v1/{path}", headers=headers, json=json, params=params)
        except httpx.HTTPError as e:
            raise AuthError(f"Could not reach the sign-in service: {type(e).__name__}", 502) from None

    @staticmethod
    def _session(data: dict) -> dict:
        user = data.get("user") or {}
        return {"access_token": data["access_token"], "refresh_token": data["refresh_token"],
                "expires_at": data.get("expires_at") or int(time.time()) + int(data.get("expires_in", 3600)),
                "user": {"id": user.get("id"), "login_id": login_id_from_email(user.get("email"))}}

    def login(self, login_id: str, password: str) -> dict:
        self._require()
        email = login_email(login_id)
        r = self._post("token", params={"grant_type": "password"}, json={"email": email, "password": password})
        if r.status_code in (400, 401, 422):
            raise AuthError("Wrong login ID or password.", 401)
        if r.status_code == 429:
            raise AuthError("Too many sign-in attempts. Wait a minute and try again.", 429)
        if r.status_code >= 400:
            raise AuthError(f"Sign-in service returned {r.status_code}.", 502)
        return self._session(r.json())

    def refresh(self, refresh_token: str) -> dict:
        self._require()
        r = self._post("token", params={"grant_type": "refresh_token"}, json={"refresh_token": refresh_token})
        if r.status_code in (400, 401, 403, 422):
            raise AuthError("Your session has ended. Please sign in again.", 401)
        if r.status_code >= 400:
            raise AuthError(f"Sign-in service returned {r.status_code}.", 502)
        return self._session(r.json())

    def logout(self, token: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._cache.pop(hashlib.sha256(token.encode()).hexdigest(), None)
        try:
            self._post("logout", token=token)
        except AuthError:
            pass  # the local session is cleared either way

    def user(self, token: str) -> dict:
        """The signed-in user for an access token: {id, login_id}. Raises AuthError(401) if it is not valid."""
        self._require()
        if not token:
            raise AuthError("Sign in first.", 401)
        key = hashlib.sha256(token.encode()).hexdigest()
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return hit[1]
        try:
            r = self._client.get(f"{self.url}/auth/v1/user",
                                 headers={"apikey": self._key, "Authorization": f"Bearer {token}"})
        except httpx.HTTPError as e:
            raise AuthError(f"Could not reach the sign-in service: {type(e).__name__}", 502) from None
        if r.status_code in (401, 403):
            raise AuthError("Your session has ended. Please sign in again.", 401)
        if r.status_code >= 400:
            raise AuthError(f"Sign-in service returned {r.status_code}.", 502)
        data = r.json()
        user = {"id": data["id"], "login_id": login_id_from_email(data.get("email")),
                "created_at": data.get("created_at")}
        with self._lock:
            if len(self._cache) > 1000:
                self._cache.clear()
            self._cache[key] = (now + TOKEN_CACHE_S, user)
        return user

    # ------------------------------------------------------------ admin (scripts only, never an API route)
    def create_user(self, login_id: str, password: str) -> dict:
        """Create a confirmed account (no e-mail verification). Used by scripts/create_test_user.py."""
        self._require()
        email = login_email(login_id)
        headers = {"apikey": self._key, "Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        r = self._client.post(f"{self.url}/auth/v1/admin/users", headers=headers,
                              json={"email": email, "password": password, "email_confirm": True,
                                    "user_metadata": {"login_id": login_id.strip().lower()}})
        if r.status_code >= 400:
            raise AuthError(f"Could not create the user ({r.status_code}): {r.text[:200]}", r.status_code)
        return r.json()
