"""YouTube search for CARA's Apps (YouTube and Music), through the official YouTube Data API v3.

* The API key lives only on the server (`YOUTUBE_API_KEY` in backend/.env); the browser never sees it.
* Free quota: 10,000 units a day; one search costs 100 units, so about 100 searches a day. Results are cached for an
  hour so repeating a request ("play it again") costs nothing.
* Only videos that may be played inside other sites are returned (`videoEmbeddable=true`). Playback itself happens in
  the browser with YouTube's own embedded player.
* "music" searches are limited to YouTube's Music category and cleaned up so the list is ONE ENTRY PER SONG
  (see `music_results`): no Shorts or long mixes, official versions first (YouTube Music's "Artist - Topic" tracks,
  VEVO, "Official audio/video"), covers / 8D / slowed / live versions pushed down unless asked for, and the other
  versions of the same song kept as spares (`alts`) in case one cannot be played. Each song also carries its `artist`
  and a `song` key, so the app can ask for "more songs by this artist" when "next" reaches the end of the list.
  This costs one extra quota unit per search (videos.list), on top of the search's 100.
* Without a key, search answers 503 with the steps to get one; playing a pasted YouTube link still works.
"""

from __future__ import annotations

import html
import re
import threading
import time

import httpx

SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
CACHE_S = 3600
MUSIC_CATEGORY = "10"
MUSIC_CANDIDATES = 25                 # one search costs 100 units whatever maxResults is: fetch more, keep the best
SONG_MIN_S, SONG_MAX_S = 70, 12 * 60  # shorter = Shorts and clips; longer = mixes, "1 hour" loops, full albums

# Versions a driver rarely means when they ask for a song (unless the request itself says so, e.g. "believer cover").
OTHER_VERSIONS = ("cover", "karaoke", "8d", "slowed", "reverb", "sped up", "nightcore", "remix", "live", "mashup",
                  "reaction", "instrumental", "kids", "choir", "tutorial", "lesson", "teaser", "status", "ringtone",
                  "bass boosted", "languages", "version", "loop", "shorts", "concert", "performance", "dance", "flashmob",
                  "piano", "guitar", "violin", "acoustic", "unplugged", "parody", "fan made", "edit")
OFFICIAL = re.compile(r"\bofficial (?:audio|music video|video|lyric video|visuali[sz]er)\b")
TITLE_NOISE = re.compile(r"\b(?:official|music|video|audio|lyrics?|lyrical|visuali[sz]er|hd|hq|4k|full|song|ft|feat"
                         r"|featuring|with|the|from|movie|film|new)\b")
QUERY_NOISE = {"song", "songs", "music", "by", "the", "play", "audio", "video", "latest", "new", "best", "top", "hits",
               "of", "a"}

NO_KEY = ("YouTube search is not set up yet: add a free YouTube Data API key as YOUTUBE_API_KEY in backend/.env and "
          "restart CARA (steps in backend/README.md). You can still paste a YouTube link to play it.")


class YouTubeError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _iso_seconds(d: str | None) -> int | None:
    """YouTube durations look like PT1H2M3S."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return None
    days, h, mi, sec = (int(x or 0) for x in m.groups())
    return ((days * 24 + h) * 60 + mi) * 60 + sec


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


SEGMENT_SEP = re.compile(r"\s*[|•]\s*|\s[-–—:]\s")


def _segments(title: str) -> list[str]:
    """Title parts: "Kesariya - Brahmastra | Ranbir, Alia | Pritam" -> [Kesariya, Brahmastra, Ranbir, Alia, Pritam]
    (brackets and hashtags removed)."""
    t = re.sub(r"[(\[{].*?[)\]}]", " ", title)
    t = re.split(r"\s#", t)[0]
    return [p.strip() for p in SEGMENT_SEP.split(t) if _words(p)]


def _norm(text: str) -> str:
    return "".join(_words(text))


def _clean_song(text: str) -> str:
    t = re.sub(r"\b(?:ft|feat|featuring)\b.*$", " ", text.lower())
    t = re.sub(r"\b\d+k\b", " ", t)                       # "8K/4K"
    return " ".join(_words(TITLE_NOISE.sub(" ", t)))


def describe(title: str, channel: str, known: frozenset[str] = frozenset()) -> dict:
    """Read a music title the way it is usually written, and say what to search for "more like this":
      * "Arijit Singh - Topic" channels (YouTube Music's own tracks): artist = channel, song = title;
      * a part that is a known artist (from official uploads in the same search): that part is the artist;
      * "Artist - Song (Official Video)" (two parts, no "|"): artist first, then the song;
      * "Song - Movie | Actors | Composer" (Indian film songs): the song first; more = other songs of that movie.
    Returns {"song": key that is the same for every upload of the song, "artist": ..., "more": search text}."""
    segs = _segments(title) or [title]
    piped = "|" in title or "•" in title
    plain_channel = re.sub(r"(?i)vevo$|\s*official$|\s*music$", "", channel).strip() or channel
    artist, song, confident = None, segs[0], False
    if channel.lower().endswith(" - topic"):
        artist, confident = channel[: -len(" - topic")].strip(), True
    else:
        hit = next((i for i, sg in enumerate(segs) if _norm(sg) in known), None)
        if hit is not None:
            artist, confident = segs[hit], True
            song = next((sg for i, sg in enumerate(segs) if i != hit), title)
        elif not piped and len(segs) >= 2 and len(segs[0].split()) <= 5:
            artist, song, confident = segs[0], segs[1], True
    artist = artist or plain_channel
    key = _clean_song(song) or " ".join(_words(title))
    film = next((sg for sg in segs[1:] if _clean_song(sg)), None) if piped else None
    if confident or not film:
        more = f"{artist} songs"
    else:
        more = f"{film} songs"                             # the film's other songs
    return {"song": key, "artist": artist, "more": more}


def song_key(title: str, channel: str, known: frozenset[str] = frozenset()) -> str:
    return describe(title, channel, known)["song"]


def music_results(items: list[dict], details: dict[str, dict], query: str, limit: int) -> list[dict]:
    """Rank and de-duplicate music search results (pure function: tested without the network).
    `items` are search results in YouTube's order; `details` maps video id -> videos.list entry."""
    q_words = [w for w in _words(query) if w not in QUERY_NOISE]
    q_text = " ".join(_words(query))
    asked = [v for v in OTHER_VERSIONS if re.search(rf"\b{re.escape(v)}\b", q_text)]   # "believer live", "... cover"
    scored = []
    for rank, it in enumerate(items):
        d = details.get(it["id"], {})
        if d.get("status", {}).get("embeddable") is False:
            continue
        secs = _iso_seconds(d.get("contentDetails", {}).get("duration"))
        title, channel = it["title"], it["channel"]
        low = f"{title.lower()} {channel.lower()}"
        is_short = "#short" in low or (secs is not None and secs < SONG_MIN_S)
        too_long = secs is not None and secs > SONG_MAX_S and not re.search(r"\b(?:mix|jukebox|playlist|nonstop|album)\b", q_text)
        if is_short or too_long:
            continue
        score = 0.0
        if channel.lower().endswith(" - topic"):
            score += 3          # YouTube Music's own track of the song
        if "vevo" in channel.lower() or OFFICIAL.search(title.lower()):
            score += 2
        if not asked and any(re.search(rf"\b{re.escape(v)}\b", low) for v in OTHER_VERSIONS):
            score -= 4
        if any(not re.search(rf"\b{re.escape(v)}\b", low) for v in asked):
            score -= 3          # the driver asked for a version ("believer cover") and this is not it
        if q_words:
            score += 2 * sum(w in low for w in q_words) / len(q_words)
        score -= rank * 0.08    # YouTube's own relevance order still counts
        scored.append((score, rank, it))
    scored.sort(key=lambda x: (-x[0], x[1]))
    # Artists named by official uploads (Topic / VEVO / "Official ...") help read titles written "Song - Artist".
    known = frozenset(_norm(describe(it["title"], it["channel"])["artist"]) for sc, _, it in scored
                      if it["channel"].lower().endswith(" - topic")
                      or (("vevo" in it["channel"].lower() or OFFICIAL.search(it["title"].lower()))
                          and "|" not in it["title"]))
    songs: dict[str, dict] = {}
    for score, _, it in scored:
        info = describe(it["title"], it["channel"], known)
        key = info["song"]
        if key in songs:
            if len(songs[key]["alts"]) < 2 and score > -2:
                songs[key]["alts"].append({k: it[k] for k in ("id", "title", "channel", "thumbnail")})
            continue
        if score <= -2 and songs:
            continue            # a cover / slowed / live version is never offered as a song of its own
        songs[key] = {**it, **info, "alts": []}
    result = list(songs.values())
    # Asked for ONE song ("believer"): keep it, plus other songs by the same artist / from the same film, not the
    # rest of the search (flashmobs, other singers' versions). The app fetches `more` when "next" runs out.
    top = result[0] if result else None
    if top and q_words and set(top["song"].split()) - QUERY_NOISE <= set(q_words) | set(_words(top["artist"])):
        result = [top] + [x for x in result[1:] if _norm(x["artist"]) == _norm(top["artist"]) or x["more"] == top["more"]]
    return result[:limit]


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
            params["maxResults"] = max(limit, MUSIC_CANDIDATES)
        items = [x for x in (_item(it) for it in self._get(SEARCH_URL, params).get("items", [])) if x]
        if kind == "music" and items:
            ids = ",".join(x["id"] for x in items)
            try:
                found = self._get(VIDEOS_URL, {"part": "contentDetails,status", "id": ids, "key": self._key})
                details = {v["id"]: v for v in found.get("items", [])}
            except YouTubeError:
                details = {}    # no lengths: still de-duplicate and rank by title
            items = music_results(items, details, q, limit) or items[:limit]
        with self._lock:
            if len(self._cache) > 500:
                self._cache.clear()
            self._cache[key] = (now + CACHE_S, items)
        return items

    def _get(self, url: str, params: dict) -> dict:
        try:
            r = self._client.get(url, params=params)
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
        return r.json()
