"""Google sign-in for CARA's YouTube app ("My YouTube": your subscriptions, playlists and liked videos).

How it works (Google's OAuth 2.0 for desktop apps):
* The driver presses "Sign in with Google". Google's OWN page opens; CARA never sees the Google password.
* Google sends the driver back to this backend's root address on this laptop (loopback, http://127.0.0.1:8000/),
  with a one-time `state` and a code that only works together with CARA's secret PKCE verifier (S256).
* Read-only access: scope `youtube.readonly` (CARA cannot post, like, subscribe or delete anything).
* The refresh token is kept ONLY on this laptop, in %LOCALAPPDATA%/CARA/youtube_accounts.json, encrypted with
  Windows DPAPI (only this Windows user on this laptop can decrypt it). One Google account per CARA driver.
  "Sign out of YouTube" revokes it at Google and deletes it.
* Configuration (backend/.env): YOUTUBE_OAUTH_CLIENT_ID and YOUTUBE_OAUTH_CLIENT_SECRET from a Google Cloud
  "Desktop app" OAuth client (steps in backend/README.md). Optional: YOUTUBE_OAUTH_REDIRECT.
* Google limit worth knowing: while the Google Cloud app is in "Testing" status, Google lets a sign-in last 7 days;
  after that the driver signs in again (CARA says so). Publishing the app removes that limit.
* Every call here costs 1 unit of the same daily YouTube quota (10,000).
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import html
import json
import logging
import os
import secrets
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

from .youtube import CHANNELS_URL, PLAYLIST_ITEMS_URL, VIDEOS_URL, YouTubeError, _thumb, _video, playable_videos

log = logging.getLogger("cara.youtube_account")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SUBSCRIPTIONS_URL = "https://www.googleapis.com/youtube/v3/subscriptions"
PLAYLISTS_URL = "https://www.googleapis.com/youtube/v3/playlists"
SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
DEFAULT_REDIRECT = "http://127.0.0.1:8000/"
PENDING_S = 600            # a sign-in must be finished within 10 minutes
LIST_CACHE_S = 300

NOT_SET_UP = ("Google sign-in is not set up yet: add YOUTUBE_OAUTH_CLIENT_ID and YOUTUBE_OAUTH_CLIENT_SECRET to "
              "backend/.env (steps in backend/README.md, \"Sign in with Google\") and restart CARA.")
SIGN_IN_FIRST = "Sign in with Google first (YouTube screen, \"Sign in with Google\")."
EXPIRED = ("Your Google sign-in has ended (Google ends sign-ins of apps in Testing after 7 days, or it was removed "
           "in your Google account). Press \"Sign in with Google\" again.")


def default_store_path() -> Path:
    base = os.environ.get("CARA_DATA_DIR") or os.environ.get("LOCALAPPDATA")
    return Path(base) / "CARA" / "youtube_accounts.json" if base else Path(__file__).resolve().parents[1] / ".data" / "youtube_accounts.json"


# ---------------------------------------------------------------- encryption at rest (Windows DPAPI)
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32  # type: ignore[attr-defined]
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):   # 0x1 = no UI
        raise OSError("Windows could not protect/unprotect the YouTube sign-in")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def seal(text: str) -> dict:
    raw = text.encode()
    if sys.platform == "win32":
        return {"dpapi": True, "data": base64.b64encode(_dpapi(raw, True)).decode()}
    return {"dpapi": False, "data": base64.b64encode(raw).decode()}   # other systems: file permissions only


def unseal(box: dict) -> str:
    raw = base64.b64decode(box["data"])
    return (_dpapi(raw, False) if box.get("dpapi") else raw).decode()


# ---------------------------------------------------------------- the account link
class GoogleYouTubeAccount:
    def __init__(self, client_id: str | None, client_secret: str | None, redirect: str | None = None,
                 store_path: Path | None = None, client: httpx.Client | None = None):
        self.client_id = (client_id or "").strip() or None
        self.client_secret = (client_secret or "").strip() or None
        self.redirect = (redirect or "").strip() or DEFAULT_REDIRECT
        self.path = store_path or default_store_path()
        self._http = client or httpx.Client(timeout=15.0)
        self._lock = threading.Lock()
        self._pending: dict[str, tuple[str, str, float]] = {}      # state -> (driver id, PKCE verifier, deadline)
        self._access: dict[str, tuple[str, float]] = {}            # driver id -> (access token, expiry)
        self._cache: dict[tuple, tuple[float, object]] = {}

    @classmethod
    def from_env(cls) -> "GoogleYouTubeAccount":
        return cls(os.environ.get("YOUTUBE_OAUTH_CLIENT_ID"), os.environ.get("YOUTUBE_OAUTH_CLIENT_SECRET"),
                   os.environ.get("YOUTUBE_OAUTH_REDIRECT"))

    @property
    def configured(self) -> bool:
        return bool(self.client_id)

    # ---- the stored links (one Google account per CARA driver)
    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            log.warning("could not read %s; treating as empty", self.path)
            return {}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def status(self, driver_id: str) -> dict:
        rec = self._load().get(driver_id)
        return {"configured": self.configured, "connected": bool(rec),
                "account": rec.get("channel") if rec else None}

    # ---- sign in
    def start(self, driver_id: str) -> str:
        if not self.configured:
            raise YouTubeError(NOT_SET_UP, 503)
        state = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        now = time.monotonic()
        with self._lock:
            self._pending = {k: v for k, v in self._pending.items() if v[2] > now}
            self._pending[state] = (driver_id, verifier, now + PENDING_S)
        return AUTH_URL + "?" + urlencode({
            "client_id": self.client_id, "redirect_uri": self.redirect, "response_type": "code", "scope": SCOPE,
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
            "access_type": "offline", "prompt": "consent select_account", "include_granted_scopes": "true"})

    def finish(self, state: str, code: str) -> dict:
        """Google sent the driver back: swap the code for tokens and remember the account. Returns the account."""
        with self._lock:
            pending = self._pending.pop(state, None)
        if not pending or pending[2] < time.monotonic():
            raise YouTubeError("This sign-in link has expired or was already used. Press \"Sign in with Google\" again.", 400)
        driver_id, verifier, _ = pending
        body = {"client_id": self.client_id, "code": code, "code_verifier": verifier,
                "grant_type": "authorization_code", "redirect_uri": self.redirect}
        if self.client_secret:
            body["client_secret"] = self.client_secret
        tok = self._token(body)
        if not tok.get("refresh_token"):
            raise YouTubeError("Google did not give CARA lasting access. Please try signing in again.", 502)
        access = tok["access_token"]
        with self._lock:
            self._access[driver_id] = (access, time.monotonic() + int(tok.get("expires_in", 3600)) - 60)
        mine = self._get_with(access, CHANNELS_URL, {"part": "snippet", "mine": "true"}).get("items", [])
        sn = (mine[0].get("snippet") or {}) if mine else {}
        account = {"title": html.unescape(sn.get("title", "")) or "Your Google account",
                   "handle": sn.get("customUrl"), "thumbnail": _thumb(sn)}
        with self._lock:
            data = self._load()
            data[driver_id] = {"refresh": seal(tok["refresh_token"]), "channel": account,
                               "connected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            self._save(data)
            self._cache = {k: v for k, v in self._cache.items() if k[0] != driver_id}
        return account

    def disconnect(self, driver_id: str) -> None:
        with self._lock:
            data = self._load()
            rec = data.pop(driver_id, None)
            self._save(data)
            self._access.pop(driver_id, None)
            self._cache = {k: v for k, v in self._cache.items() if k[0] != driver_id}
        if rec:
            try:
                self._http.post(REVOKE_URL, data={"token": unseal(rec["refresh"])})
            except Exception:          # already revoked / offline: it is deleted here anyway
                log.info("revoke at Google failed; the local sign-in is deleted")

    # ---- tokens
    def _token(self, body: dict) -> dict:
        try:
            r = self._http.post(TOKEN_URL, data=body)
        except httpx.HTTPError as e:
            raise YouTubeError(f"Could not reach Google ({type(e).__name__}). Check the internet connection.") from None
        if r.status_code >= 400:
            err = (r.json() if r.headers.get("content-type", "").startswith("application/json") else {}).get("error", "")
            if err == "invalid_grant":
                raise YouTubeError(EXPIRED, 401)
            if err in ("invalid_client", "unauthorized_client"):
                raise YouTubeError("Google refused CARA's sign-in settings: check YOUTUBE_OAUTH_CLIENT_ID and "
                                   "YOUTUBE_OAUTH_CLIENT_SECRET in backend/.env (a \"Desktop app\" client).", 502)
            raise YouTubeError(f"Google sign-in failed ({r.status_code} {err}).", 502)
        return r.json()

    def _access_token(self, driver_id: str) -> str:
        with self._lock:
            hit = self._access.get(driver_id)
            if hit and hit[1] > time.monotonic():
                return hit[0]
            rec = self._load().get(driver_id)
        if not rec:
            raise YouTubeError(SIGN_IN_FIRST, 401)
        body = {"client_id": self.client_id, "grant_type": "refresh_token", "refresh_token": unseal(rec["refresh"])}
        if self.client_secret:
            body["client_secret"] = self.client_secret
        try:
            tok = self._token(body)
        except YouTubeError as e:
            if e.status == 401:        # ended at Google: forget it here too
                with self._lock:
                    data = self._load()
                    data.pop(driver_id, None)
                    self._save(data)
            raise
        with self._lock:
            self._access[driver_id] = (tok["access_token"], time.monotonic() + int(tok.get("expires_in", 3600)) - 60)
        return tok["access_token"]

    def _get_with(self, access: str, url: str, params: dict) -> dict:
        try:
            r = self._http.get(url, params=params, headers={"Authorization": f"Bearer {access}"})
        except httpx.HTTPError as e:
            raise YouTubeError(f"Could not reach YouTube ({type(e).__name__}). Check the internet connection.") from None
        if r.status_code == 403 and "quota" in r.text.lower():
            raise YouTubeError("Today's free YouTube limit is used up. It resets at midnight Pacific time.", 429)
        if r.status_code == 401:
            raise YouTubeError(EXPIRED, 401)
        if r.status_code >= 400:
            raise YouTubeError(f"YouTube returned {r.status_code}.", 502)
        return r.json()

    def _get(self, driver_id: str, url: str, params: dict) -> dict:
        try:
            return self._get_with(self._access_token(driver_id), url, params)
        except YouTubeError as e:
            if e.status != 401:
                raise
            with self._lock:           # the access token was refused: get a fresh one once
                self._access.pop(driver_id, None)
            return self._get_with(self._access_token(driver_id), url, params)

    def _cached(self, key: tuple, make):
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]
        value = make()
        with self._lock:
            self._cache[key] = (time.monotonic() + LIST_CACHE_S, value)
        return value

    def _videos(self, driver_id: str, rows: list[dict]) -> list[dict]:
        if not rows:
            return []
        found = self._get(driver_id, VIDEOS_URL, {"part": "contentDetails,status,statistics",
                                                  "id": ",".join(r["id"] for r in rows[:50])})
        return playable_videos(rows, {v["id"]: v for v in found.get("items", [])})

    # ---- "My YouTube"
    def subscriptions(self, driver_id: str) -> list[dict]:
        def make():
            items = self._get(driver_id, SUBSCRIPTIONS_URL, {"part": "snippet", "mine": "true", "maxResults": 50,
                                                             "order": "alphabetical"}).get("items", [])
            out = []
            for it in items:
                sn = it.get("snippet") or {}
                cid = (sn.get("resourceId") or {}).get("channelId")
                if cid:
                    out.append({"id": cid, "title": html.unescape(sn.get("title", "")), "thumbnail": _thumb(sn),
                                "description": html.unescape(sn.get("description", ""))[:160]})
            return out
        return self._cached((driver_id, "subscriptions"), make)

    def playlists(self, driver_id: str) -> list[dict]:
        def make():
            items = self._get(driver_id, PLAYLISTS_URL, {"part": "snippet,contentDetails", "mine": "true",
                                                         "maxResults": 50}).get("items", [])
            return [{"id": it["id"], "title": html.unescape((it.get("snippet") or {}).get("title", "")),
                     "thumbnail": _thumb(it.get("snippet") or {}),
                     "count": (it.get("contentDetails") or {}).get("itemCount")} for it in items]
        return self._cached((driver_id, "playlists"), make)

    def liked(self, driver_id: str) -> list[dict]:
        def make():
            vids = self._get(driver_id, VIDEOS_URL, {"part": "snippet,contentDetails,status,statistics",
                                                     "myRating": "like", "maxResults": 50}).get("items", [])
            rows = [_video(v["id"], v.get("snippet") or {}) for v in vids]
            return playable_videos(rows, {v["id"]: v for v in vids})
        return self._cached((driver_id, "liked"), make)

    def playlist(self, driver_id: str, playlist_id: str) -> list[dict]:
        def make():
            items = self._get(driver_id, PLAYLIST_ITEMS_URL, {"part": "snippet,contentDetails", "maxResults": 50,
                                                              "playlistId": playlist_id}).get("items", [])
            rows = []
            for it in items:
                sn = it.get("snippet") or {}
                vid = (it.get("contentDetails") or {}).get("videoId")
                if vid and sn.get("title") not in ("Private video", "Deleted video"):
                    rows.append(_video(vid, sn, channel=sn.get("videoOwnerChannelTitle", "")))
            return self._videos(driver_id, rows)
        return self._cached((driver_id, "playlist", playlist_id), make)


def result_page(ok: bool, message: str) -> str:
    """The small page Google's sign-in window lands on (it closes itself after a moment)."""
    color = "#7dd3fc" if ok else "#fca5a5"
    title = "Signed in to YouTube" if ok else "Sign-in did not work"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>CARA: {title}</title></head>
<body style="margin:0;height:100vh;display:flex;align-items:center;justify-content:center;background:#0f141a;
color:#e2e8f0;font-family:system-ui,sans-serif"><div style="max-width:28rem;text-align:center;padding:2rem">
<h1 style="color:{color};font-size:1.4rem">{html.escape(title)}</h1><p>{html.escape(message)}</p>
<p style="opacity:.7;font-size:.85rem">You can close this window and go back to CARA.</p></div>
<script>setTimeout(function(){{window.close()}}, {2500 if ok else 15000});</script></body></html>"""


__all__ = ["GoogleYouTubeAccount", "result_page", "seal", "unseal"]
