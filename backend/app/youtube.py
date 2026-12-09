"""YouTube search for CARA's Apps (YouTube and Music), through the official YouTube Data API v3.

* The API key lives only on the server (`YOUTUBE_API_KEY` in backend/.env); the browser never sees it.
* Free quota: 10,000 units a day; one search costs 100 units, so about 100 searches a day. Results are cached for an
  hour so repeating a request ("play it again") costs nothing.
* Only videos that may be played inside other sites are returned (`videoEmbeddable=true`); "music" searches are limited
  to YouTube's Music category. Playback itself happens in the browser with YouTube's own embedded player.
* Without a key, search answers 503 with the steps to get one; playing a pasted YouTube link still works.
"""

from __future__ import annotations

import html
import threading
import time

import httpx

SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
CACHE_S = 3600
MUSIC_CATEGORY = "10"

NO_KEY = ("YouTube search is not set up yet: add a free YouTube Data API key as YOUTUBE_API_KEY in backend/.env and "
          "restart CARA (steps in backend/README.md). You can still paste a YouTube link to play it.")


class YouTubeError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _item(it: dict) -> dict | None:
    vid = (it.get("id") or {}).get("videoId")
    if not vid:
        return None
    sn = it.get("snippet") or {}
    thumbs = sn.get("thumbnails") or {}
    thumb = (thumbs.get("medium") or thumbs.get("high") or thumbs.get("default") or {}).get("url")
    return {"id": vid, "title": html.unescape(sn.get("title", "")), "channel": html.unescape(sn.get("channelTitle", "")),
            "thumbnail": thumb, "published": sn.get("publishedAt")}


class YouTubeSearch:
    def __init__(self, key: str | None, client: httpx.Client | None = None):
        self._key = (key or "").strip() or None
        self._client = client or httpx.Client(timeout=10.0)
        self._cache: dict[tuple, tuple[float, list]] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self._key is not None

    def search(self, query: str, kind: str = "video", limit: int = 8) -> list[dict]:
        q = " ".join(query.split())[:120]
        if not q:
            raise YouTubeError("Say or type what to search for.", 422)
        if not self.enabled:
            raise YouTubeError(NO_KEY, 503)
        key = (q.lower(), kind, limit)
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return hit[1]
        params = {"part": "snippet", "q": q, "type": "video", "maxResults": limit, "videoEmbeddable": "true",
                  "safeSearch": "moderate", "key": self._key}
        if kind == "music":
            params["videoCategoryId"] = MUSIC_CATEGORY
        try:
            r = self._client.get(SEARCH_URL, params=params)
        except httpx.HTTPError as e:
            raise YouTubeError(f"Could not reach YouTube ({type(e).__name__}). Check the internet connection.") from None
        if r.status_code == 403 and "quota" in r.text.lower():
            raise YouTubeError("Today's free YouTube search limit (about 100 searches) is used up. It resets at "
                               "midnight Pacific time; pasting a YouTube link still works.", 429)
        if r.status_code in (400, 403) and ("key" in r.text.lower() or "api" in r.text.lower()):
            raise YouTubeError("YouTube refused the API key. Check YOUTUBE_API_KEY in backend/.env and that the "
                               "YouTube Data API v3 is enabled for it.", 502)
        if r.status_code >= 400:
            raise YouTubeError(f"YouTube returned {r.status_code}.", 502)
        items = [x for x in (_item(it) for it in r.json().get("items", [])) if x]
        with self._lock:
            if len(self._cache) > 500:
                self._cache.clear()
            self._cache[key] = (now + CACHE_S, items)
        return items
