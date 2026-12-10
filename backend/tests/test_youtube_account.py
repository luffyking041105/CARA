"""'Sign in with Google' for the YouTube app (app/youtube_account.py and its routes), against a fake Google.

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.youtube import YouTubeError  # noqa: E402
from app.youtube_account import GoogleYouTubeAccount, seal, unseal  # noqa: E402


class FakeGoogle:
    """Token endpoint (with PKCE check), revoke, and the YouTube 'mine' endpoints."""

    def __init__(self):
        self.requests, self.challenge, self.revoked = [], None, []
        self.refresh_ok = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/token":
            form = parse_qs(request.content.decode())
            if form["grant_type"] == ["authorization_code"]:
                verifier = form["code_verifier"][0]
                calc = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
                if calc != self.challenge or form["code"] != ["good-code"]:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                return httpx.Response(200, json={"access_token": "acc-1", "expires_in": 3600, "refresh_token": "ref-1"})
            if not self.refresh_ok:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "acc-2", "expires_in": 3600})
        if path == "/revoke":
            self.revoked.append(parse_qs(request.content.decode())["token"][0])
            return httpx.Response(200)
        assert request.headers["Authorization"].startswith("Bearer "), "YouTube 'mine' calls use the user's token"
        sn = lambda t: {"title": t, "channelTitle": "Ch", "thumbnails": {"default": {"url": f"https://i/{t}"}}}
        if path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"snippet": {**sn("luffyking110418"), "customUrl": "@luffyking110418"}}]})
        if path.endswith("/subscriptions"):
            return httpx.Response(200, json={"items": [{"snippet": {**sn("MrBeast"), "resourceId": {"channelId": "UCbeast"}}}]})
        if path.endswith("/playlists"):
            return httpx.Response(200, json={"items": [{"id": "PL1", "snippet": sn("Drive songs"), "contentDetails": {"itemCount": 2}}]})
        if path.endswith("/playlistItems"):
            return httpx.Response(200, json={"items": [{"snippet": {**sn("Song A"), "videoOwnerChannelTitle": "Artist"}, "contentDetails": {"videoId": "a1"}},
                                                       {"snippet": sn("Private video"), "contentDetails": {"videoId": "p1"}}]})
        if path.endswith("/videos") and request.url.params.get("myRating") == "like":
            return httpx.Response(200, json={"items": [{"id": "l1", "snippet": sn("Liked one"), "contentDetails": {"duration": "PT4M"},
                                                        "status": {"embeddable": True}, "statistics": {"viewCount": "2000"}}]})
        if path.endswith("/videos"):
            return httpx.Response(200, json={"items": [{"id": "a1", "contentDetails": {"duration": "PT3M"}, "status": {"embeddable": True}}]})
        return httpx.Response(404)


def make(tmp: Path, fake: FakeGoogle) -> GoogleYouTubeAccount:
    return GoogleYouTubeAccount("cid.apps.googleusercontent.com", "secret", store_path=tmp / "acc.json",
                                client=httpx.Client(transport=httpx.MockTransport(fake)))


def sign_in(g: GoogleYouTubeAccount, fake: FakeGoogle, driver: str = "u-1") -> dict:
    url = urlparse(g.start(driver))
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    fake.challenge = q["code_challenge"]
    return g.finish(q["state"], "good-code")


class TestGoogleAccount(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.fake = FakeGoogle()
        self.g = make(self.tmp, self.fake)

    def test_sign_in_url_is_read_only_pkce_and_loopback(self):
        q = {k: v[0] for k, v in parse_qs(urlparse(self.g.start("u-1")).query).items()}
        self.assertEqual(q["scope"], "https://www.googleapis.com/auth/youtube.readonly")
        self.assertEqual((q["code_challenge_method"], q["redirect_uri"], q["access_type"]), ("S256", "http://127.0.0.1:8000/", "offline"))
        self.assertNotIn("client_secret", q)

    def test_sign_in_stores_encrypted_token_on_this_laptop(self):
        account = sign_in(self.g, self.fake)
        self.assertEqual((account["title"], account["handle"]), ("luffyking110418", "@luffyking110418"))
        raw = (self.tmp / "acc.json").read_text()
        self.assertNotIn("ref-1", raw)                                   # never stored in plain text
        self.assertEqual(unseal(json.loads(raw)["u-1"]["refresh"]), "ref-1")
        self.assertEqual(self.g.status("u-1")["connected"], True)
        self.assertEqual(self.g.status("someone-else")["connected"], False)  # per CARA driver

    def test_state_is_one_time_and_pkce_is_checked(self):
        url = urlparse(self.g.start("u-1"))
        state = parse_qs(url.query)["state"][0]
        self.fake.challenge = "something-else"
        with self.assertRaises(YouTubeError):
            self.g.finish(state, "good-code")                            # wrong verifier: Google refuses
        with self.assertRaises(YouTubeError) as cm:
            self.g.finish(state, "good-code")                            # state already used
        self.assertEqual(cm.exception.status, 400)

    def test_my_youtube_lists(self):
        sign_in(self.g, self.fake)
        self.assertEqual(self.g.subscriptions("u-1")[0]["id"], "UCbeast")
        self.assertEqual(self.g.playlists("u-1")[0], {"id": "PL1", "title": "Drive songs", "thumbnail": "https://i/Drive songs", "count": 2})
        self.assertEqual([v["id"] for v in self.g.playlist("u-1", "PL1")], ["a1"])   # private video left out
        self.assertEqual(self.g.liked("u-1")[0]["views"], "2K")

    def test_expired_sign_in_is_forgotten_and_explained(self):
        sign_in(self.g, self.fake)
        g2 = make(self.tmp, self.fake)                                   # new process: must refresh the token
        self.fake.refresh_ok = False
        with self.assertRaises(YouTubeError) as cm:
            g2.subscriptions("u-1")
        self.assertEqual(cm.exception.status, 401)
        self.assertIn("Sign in with Google", str(cm.exception))
        self.assertFalse(g2.status("u-1")["connected"])

    def test_sign_out_revokes_at_google(self):
        sign_in(self.g, self.fake)
        self.g.disconnect("u-1")
        self.assertEqual(self.fake.revoked, ["ref-1"])
        self.assertFalse(self.g.status("u-1")["connected"])

    def test_not_set_up(self):
        g = GoogleYouTubeAccount(None, None, store_path=self.tmp / "x.json")
        self.assertFalse(g.status("u-1")["configured"])
        with self.assertRaises(YouTubeError) as cm:
            g.start("u-1")
        self.assertEqual(cm.exception.status, 503)

    def test_seal_roundtrip(self):
        self.assertEqual(unseal(seal("secret value")), "secret value")


class FakeAuth:
    enabled = True

    def user(self, token):
        from app.auth import AuthError
        if token != "tok":
            raise AuthError("Your session has ended. Please sign in again.", 401)
        return {"id": "u-1", "login_id": "driver"}


class TestAccountRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.client = cls.ctx.__enter__()
        cls.original = (app.state.auth, app.state.google)

    @classmethod
    def tearDownClass(cls):
        app.state.auth, app.state.google = cls.original
        cls.ctx.__exit__(None, None, None)

    def test_flow_through_the_api(self):
        H = {"Authorization": "Bearer tok"}
        app.state.auth = FakeAuth()
        fake = FakeGoogle()
        app.state.google = make(Path(tempfile.mkdtemp()), fake)
        self.assertEqual(self.client.post("/apps/youtube/account/connect").status_code, 401)
        url = self.client.post("/apps/youtube/account/connect", headers=H).json()["url"]
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        fake.challenge = q["code_challenge"]
        page = self.client.get(f"/?state={q['state']}&code=good-code")          # Google's window comes back here
        self.assertEqual(page.status_code, 200)
        self.assertIn("Signed in to YouTube", page.text)
        self.assertEqual(self.client.get("/apps/youtube/account", headers=H).json()["account"]["title"], "luffyking110418")
        self.assertEqual(self.client.get("/apps/youtube/mine/liked", headers=H).json()["items"][0]["id"], "l1")
        self.assertEqual(self.client.get("/apps/youtube/mine/playlist", headers=H).status_code, 422)
        self.assertEqual(self.client.get("/?state=x&error=access_denied").status_code, 400)
        self.assertEqual(self.client.get("/").json()["service"], "CARA API")      # plain root unchanged
        self.assertEqual(self.client.delete("/apps/youtube/account", headers=H).json(), {"connected": False})


if __name__ == "__main__":
    unittest.main()
