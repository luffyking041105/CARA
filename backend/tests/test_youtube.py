"""YouTube search for the Apps screen (app/youtube.py, GET /apps/youtube/search), against a fake YouTube Data API.

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.youtube import YouTubeError, YouTubeSearch, describe, music_results  # noqa: E402

ITEMS = [
    {"id": {"kind": "youtube#video", "videoId": "abc123"},
     "snippet": {"title": "Shape of You &amp; more", "channelTitle": "Ed&#39;s Channel", "publishedAt": "2017-01-30",
                 "thumbnails": {"medium": {"url": "https://i.ytimg.com/vi/abc123/mqdefault.jpg"}}}},
    {"id": {"kind": "youtube#channel", "channelId": "UCx"}, "snippet": {"title": "a channel"}},   # not a video: dropped
]


class FakeYouTube:
    def __init__(self, status: int = 200, body: dict | str | None = None, details: dict | None = None):
        self.requests, self.status, self.body, self.details = [], status, body, details or {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path.endswith("/videos"):       # lengths for music results
            ids = request.url.params["id"].split(",")
            return httpx.Response(200, json={"items": [{"id": i, **self.details[i]} for i in ids if i in self.details]})
        if isinstance(self.body, str):
            return httpx.Response(self.status, text=self.body)
        return httpx.Response(self.status, json=self.body if self.body is not None else {"items": ITEMS})


def yt(fake: FakeYouTube, key: str | None = "test-key") -> YouTubeSearch:
    return YouTubeSearch(key, client=httpx.Client(transport=httpx.MockTransport(fake)))


class TestYouTubeSearch(unittest.TestCase):
    def test_results_and_parameters(self):
        fake = FakeYouTube()
        items = yt(fake).search("  shape   of you ", kind="video")
        self.assertEqual(items, [{"id": "abc123", "title": "Shape of You & more", "channel": "Ed's Channel",
                                  "thumbnail": "https://i.ytimg.com/vi/abc123/mqdefault.jpg", "published": "2017-01-30"}])
        p = dict(fake.requests[0].url.params)
        self.assertEqual((p["q"], p["type"], p["videoEmbeddable"], p["key"]), ("shape of you", "video", "true", "test-key"))
        self.assertNotIn("videoCategoryId", p)
        music = yt(fake).search("shape of you", kind="music")
        p = dict(fake.requests[1].url.params)
        self.assertEqual((p["videoCategoryId"], p["maxResults"]), ("10", "25"))
        self.assertTrue(fake.requests[2].url.path.endswith("/videos"))     # lengths: +1 quota unit
        self.assertEqual((music[0]["id"], music[0]["song"], music[0]["alts"]), ("abc123", "shape of you more", []))

    def test_cache_saves_quota(self):
        fake = FakeYouTube()
        s = yt(fake)
        s.search("Shape of you")
        s.search("shape of YOU")
        self.assertEqual(len(fake.requests), 1)

    def test_errors(self):
        with self.assertRaises(YouTubeError) as cm:
            yt(FakeYouTube(), key=None).search("x")
        self.assertEqual(cm.exception.status, 503)
        self.assertIn("YOUTUBE_API_KEY", str(cm.exception))
        with self.assertRaises(YouTubeError) as cm:
            yt(FakeYouTube(403, '{"error": {"errors": [{"reason": "quotaExceeded"}]}}')).search("x")
        self.assertEqual(cm.exception.status, 429)
        with self.assertRaises(YouTubeError) as cm:
            yt(FakeYouTube(400, '{"error": {"message": "API key not valid"}}')).search("x")
        self.assertEqual(cm.exception.status, 502)
        with self.assertRaises(YouTubeError) as cm:
            yt(FakeYouTube()).search("   ")
        self.assertEqual(cm.exception.status, 422)


def res(vid, title, channel):
    return {"id": vid, "title": title, "channel": channel, "thumbnail": None, "published": None}


def length(secs, embeddable=True):
    return {"contentDetails": {"duration": f"PT{secs // 60}M{secs % 60}S"}, "status": {"embeddable": embeddable}}


class TestMusicResults(unittest.TestCase):
    """Real titles from a "believer" search (2026-12-10): Shorts, covers and copies of the same song."""

    BELIEVER = [
        (res("a", "Imagine Dragons - Believer (Lyrics)", "7clouds"), 205),
        (res("b", "Imagine Dragons - Believer (Official Music Video)", "ImagineDragonsVEVO"), 217),
        (res("c", "Imagine Dragons - Believer - Pinkpop 2017 (HD Live Show)", "Summervibzz"), 227),
        (res("d", "Imagine Dragons - Believer | One Voice Children's Choir | Kids Cover", "One Voice Children's Choir"), 208),
        (res("e", "Believer in 6 Languages! Imagine Dragons #shorts #tamil", "Shrivishnu"), 35),
        (res("f", "BELIEVER SONG LYRICS #song #english", "Annz Melolyrics"), 24),
        (res("g", "Imagine Dragons - Believer (8D AUDIO)", "8D TUNES"), 210),
        (res("h", "Incredible Believer Flashmob with 100 artists in the streets", "Julien Cohen"), 260),
    ]

    def run_music(self, rows, query):
        return music_results([r for r, _ in rows], {r["id"]: length(n) for r, n in rows}, query, 8)

    def test_one_song_official_first_no_shorts_or_covers(self):
        out = self.run_music(self.BELIEVER, "believer")
        self.assertEqual([x["id"] for x in out], ["b"])                        # one song, the official video
        self.assertEqual([a["id"] for a in out[0]["alts"]], ["a"])             # spare upload; never Shorts/covers
        self.assertEqual((out[0]["song"], out[0]["artist"], out[0]["more"]), ("believer", "Imagine Dragons", "Imagine Dragons songs"))

    def test_asking_for_a_version_keeps_it(self):
        out = self.run_music(self.BELIEVER, "believer kids cover")
        self.assertEqual(out[0]["id"], "d")

    def test_artist_search_lists_different_songs(self):
        rows = [(res("1", "Humdard", "Arijit Singh - Topic"), 261), (res("2", "Arijit Singh Playlist - Night Drive", "Sony Music India"), 5536),
                (res("3", "Kesariya (From \"Brahmastra\")", "Arijit Singh - Topic"), 269), (res("4", "Satranga", "Arijit Singh - Topic"), 272),
                (res("5", "Kesariya (Lyrics) Full Song - Brahmastra | Arijit Singh", "7clouds"), 270)]
        out = self.run_music(rows, "arijit singh songs")
        self.assertEqual([x["song"] for x in out], ["humdard", "kesariya", "satranga"])   # no 1.5-hour mix, no repeat
        self.assertEqual(out[1]["alts"][0]["id"], "5")
        self.assertTrue(all(x["artist"] == "Arijit Singh" for x in out))

    def test_reading_titles(self):
        known = frozenset({"edsheeran"})
        self.assertEqual(describe("Shape of You – Ed Sheeran (Lyrics)", "Some Channel", known)["song"], "shape of you")
        film = describe("Kesariya - Official Lyric|Brahmāstra|Ranbir, Alia |Pritam", "SonyMusicIndiaVEVO")
        self.assertEqual((film["song"], film["more"]), ("kesariya", "Brahmāstra songs"))   # more from the same film
        self.assertEqual(describe("Kesariya 8K/4K Music Video | Arijit Singh", "Sony Music India", frozenset({"arijitsingh"}))["artist"],
                         "Arijit Singh")

    def test_not_embeddable_is_dropped(self):
        rows = [res("x", "Imagine Dragons - Believer (Official Music Video)", "ImagineDragonsVEVO"), res("y", "Imagine Dragons - Believer (Lyrics)", "7clouds")]
        out = music_results(rows, {"x": length(217, embeddable=False), "y": length(205)}, "believer", 8)
        self.assertEqual([x["id"] for x in out], ["y"])


class FakeYouTubeApi:
    """Answers search / videos / channels / playlistItems like the real API (shapes copied from real responses)."""

    def __init__(self):
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        p, path = request.url.params, request.url.path
        snip = lambda t, ch="Chan": {"title": t, "channelTitle": ch, "thumbnails": {"medium": {"url": f"https://i/{t}.jpg"}}}
        if path.endswith("/search") and p.get("type") == "video,channel":
            return httpx.Response(200, json={"items": [
                {"id": {"kind": "youtube#channel", "channelId": "UCbeast0000000000000000"}, "snippet": snip("MrBeast")},
                {"id": {"kind": "youtube#video", "videoId": "v1"}, "snippet": snip("Big video", "MrBeast")},
                {"id": {"kind": "youtube#video", "videoId": "v2"}, "snippet": snip("A Short #shorts", "MrBeast")},
                {"id": {"kind": "youtube#video", "videoId": "v3"}, "snippet": snip("Not embeddable", "MrBeast")}]})
        if path.endswith("/search") and p.get("type") == "channel":
            return httpx.Response(200, json={"items": [{"id": {"kind": "youtube#channel", "channelId": "UCtseries000000000000000"}}]})
        if path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": p["id"], "snippet": {**snip("T-Series"), "customUrl": "@tseries"},
                                                        "statistics": {"subscriberCount": "317000000", "videoCount": "24000"},
                                                        "contentDetails": {"relatedPlaylists": {"uploads": "UUtseries"}}}]})
        if path.endswith("/playlistItems"):
            return httpx.Response(200, json={"items": [{"snippet": snip("Song A"), "contentDetails": {"videoId": "s1"}},
                                                       {"snippet": snip("Song B"), "contentDetails": {"videoId": "s2"}}]})
        if path.endswith("/videos") and p.get("chart") == "mostPopular":
            name = "music" if p.get("videoCategoryId") == "10" else "trend"
            return httpx.Response(200, json={"items": [{"id": f"{name}1", "snippet": snip(f"{name} one"), **length(300),
                                                        "statistics": {"viewCount": "1500000"}}]})
        if path.endswith("/videos"):
            det = {"v1": length(600), "v2": length(30), "v3": length(200, embeddable=False), "s1": length(240), "s2": length(45)}
            return httpx.Response(200, json={"items": [{"id": i, **det[i]} for i in p["id"].split(",") if i in det]})
        return httpx.Response(404, json={})


class TestYouTubeApp(unittest.TestCase):
    def setUp(self):
        self.fake = FakeYouTubeApi()
        self.yt = YouTubeSearch("k", client=httpx.Client(transport=httpx.MockTransport(self.fake)))

    def test_search_page_has_channels_and_no_shorts(self):
        page = self.yt.search_page("mr beast")
        self.assertEqual([c["title"] for c in page["channels"]], ["MrBeast"])
        self.assertEqual([v["id"] for v in page["items"]], ["v1"])          # no Short, no unplayable video
        self.assertEqual(page["items"][0]["seconds"], 600)

    def test_channel_by_name(self):
        r = self.yt.channel("T-Series")
        self.assertEqual((r["channel"]["title"], r["channel"]["handle"], r["channel"]["subscribers"]), ("T-Series", "@tseries", "317M"))
        self.assertEqual([v["id"] for v in r["items"]], ["s1"])
        self.assertEqual(r["items"][0]["channel"], "T-Series")
        before = len(self.fake.requests)
        self.yt.channel("t-series")                                           # cached: no quota used
        self.assertEqual(len(self.fake.requests), before)

    def test_home_sections(self):
        h = self.yt.home("IN")
        self.assertEqual([s["title"] for s in h["sections"]], ["Trending in India", "Trending music"])
        self.assertEqual(h["sections"][0]["items"][0]["views"], "1.5M")


class FakeAuth:
    enabled = True

    def user(self, token):
        from app.auth import AuthError
        if token != "tok":
            raise AuthError("Your session has ended. Please sign in again.", 401)
        return {"id": "u-1", "login_id": "driver"}


class TestYouTubeApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.client = cls.ctx.__enter__()
        cls.original = (app.state.auth, app.state.youtube)

    @classmethod
    def tearDownClass(cls):
        app.state.auth, app.state.youtube = cls.original
        cls.ctx.__exit__(None, None, None)

    def setUp(self):
        app.state.auth = FakeAuth()
        self.fake = FakeYouTube()
        app.state.youtube = yt(self.fake)

    def test_search_route(self):
        H = {"Authorization": "Bearer tok"}
        self.assertEqual(self.client.get("/apps/youtube/search?q=x").status_code, 401)        # signed in only
        r = self.client.get("/apps/youtube/search?q=shape%20of%20you&kind=music", headers=H)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["items"][0]["id"], "abc123")
        self.assertEqual(self.client.get("/apps/youtube/search?q=x&kind=films", headers=H).status_code, 422)
        self.assertEqual(self.client.get("/apps/youtube/status", headers=H).json(), {"search_enabled": True})
        app.state.youtube = yt(self.fake, key=None)
        r = self.client.get("/apps/youtube/search?q=x", headers=H)
        self.assertEqual(r.status_code, 503)
        self.assertEqual(self.client.get("/apps/youtube/status", headers=H).json(), {"search_enabled": False})

    def test_home_and_channel_routes(self):
        H = {"Authorization": "Bearer tok"}
        app.state.youtube = YouTubeSearch("k", client=httpx.Client(transport=httpx.MockTransport(FakeYouTubeApi())))
        self.assertEqual(self.client.get("/apps/youtube/home").status_code, 401)
        self.assertEqual(len(self.client.get("/apps/youtube/home", headers=H).json()["sections"]), 2)
        r = self.client.get("/apps/youtube/channel?q=T-Series", headers=H)
        self.assertEqual(r.json()["channel"]["title"], "T-Series")
        self.assertEqual(self.client.get("/apps/youtube/channel?id=not-an-id", headers=H).status_code, 422)
        self.assertEqual(self.client.get("/apps/youtube/channel", headers=H).status_code, 422)
        r = self.client.get("/apps/youtube/search?q=mr%20beast&kind=video", headers=H)
        self.assertEqual(r.json()["channels"][0]["title"], "MrBeast")


if __name__ == "__main__":
    unittest.main()
