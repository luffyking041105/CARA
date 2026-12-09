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
from app.youtube import YouTubeError, YouTubeSearch  # noqa: E402

ITEMS = [
    {"id": {"kind": "youtube#video", "videoId": "abc123"},
     "snippet": {"title": "Shape of You &amp; more", "channelTitle": "Ed&#39;s Channel", "publishedAt": "2017-01-30",
                 "thumbnails": {"medium": {"url": "https://i.ytimg.com/vi/abc123/mqdefault.jpg"}}}},
    {"id": {"kind": "youtube#channel", "channelId": "UCx"}, "snippet": {"title": "a channel"}},   # not a video: dropped
]


class FakeYouTube:
    def __init__(self, status: int = 200, body: dict | str | None = None):
        self.requests, self.status, self.body = [], status, body

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.body, str):
            return httpx.Response(self.status, text=self.body)
        return httpx.Response(self.status, json=self.body if self.body is not None else {"items": ITEMS})


def yt(fake: FakeYouTube, key: str | None = "test-key") -> YouTubeSearch:
    return YouTubeSearch(key, client=httpx.Client(transport=httpx.MockTransport(fake)))


class TestYouTubeSearch(unittest.TestCase):
    def test_results_and_parameters(self):
        fake = FakeYouTube()
        items = yt(fake).search("  shape   of you ", kind="music")
        self.assertEqual(items, [{"id": "abc123", "title": "Shape of You & more", "channel": "Ed's Channel",
                                  "thumbnail": "https://i.ytimg.com/vi/abc123/mqdefault.jpg", "published": "2017-01-30"}])
        p = dict(fake.requests[0].url.params)
        self.assertEqual((p["q"], p["type"], p["videoEmbeddable"], p["videoCategoryId"], p["key"]),
                         ("shape of you", "video", "true", "10", "test-key"))
        yt(fake).search("cats", kind="video")
        self.assertNotIn("videoCategoryId", dict(fake.requests[1].url.params))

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


if __name__ == "__main__":
    unittest.main()
