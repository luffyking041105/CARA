"""Sign-in, profile, avatar and Journey Insights tests, against fake Supabase Auth / REST endpoints (no network).

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import base64
import json
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import profiles  # noqa: E402
from app.auth import AuthError, SupabaseAuth, login_email  # noqa: E402
from app.main import app  # noqa: E402
from test_storage import A, B, FakeAuth, FakeSupabase, URL, KEY, assess_body, store_with  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgAAIAAAUAAXpeqz8AAAAASUVORK5CYII=")
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32


def data_url(raw: bytes, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


class FakeGoTrue:
    """Minimal Supabase Auth imitation: one user `testdriver` / `right-password`."""

    def __init__(self):
        self.requests = []
        self.accounts = {"testdriver@cara.test": "right-password"}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path, params = request.url.path, dict(request.url.params)
        user = {"id": "u-1", "email": "testdriver@cara.test", "created_at": "2026-12-09T10:00:00Z"}
        session = {"access_token": "acc", "refresh_token": "ref", "expires_in": 3600, "user": user}
        if path == "/auth/v1/admin/users" and request.method == "POST":
            body = json.loads(request.content)
            if request.headers.get("authorization") != f"Bearer {KEY}":
                return httpx.Response(403, json={"msg": "not admin"})
            if body["email"] in self.accounts:
                return httpx.Response(422, json={"code": "email_exists", "msg": "already been registered"})
            assert body["email_confirm"] is True                       # no e-mail verification
            self.accounts[body["email"]] = body["password"]
            return httpx.Response(200, json={"id": "u-new", "email": body["email"]})
        if path.startswith("/auth/v1/admin/users/") and request.method == "PUT":
            if request.headers.get("authorization") != f"Bearer {KEY}":
                return httpx.Response(403, json={"msg": "not admin"})
            uid = path.rsplit("/", 1)[1]
            email = "testdriver@cara.test" if uid == "u-1" else None
            if email is None:
                return httpx.Response(404, json={"msg": "user not found"})
            self.accounts[email] = json.loads(request.content)["password"]
            return httpx.Response(200, json={"id": uid, "email": email})
        if path == "/auth/v1/token" and params.get("grant_type") == "password":
            body = json.loads(request.content)
            ok = self.accounts.get(body["email"]) == body["password"]
            sess = {**session, "user": {**user, "id": "u-1" if body["email"].startswith("testdriver@") else "u-new",
                                        "email": body["email"]}}
            return httpx.Response(200, json=sess) if ok else httpx.Response(400, json={"error": "invalid_grant"})
        if path == "/auth/v1/token" and params.get("grant_type") == "refresh_token":
            ok = json.loads(request.content) == {"refresh_token": "ref"}
            return httpx.Response(200, json=session) if ok else httpx.Response(400, json={"error": "invalid_grant"})
        if path == "/auth/v1/user":
            ok = request.headers.get("authorization") == "Bearer acc"
            return httpx.Response(200, json=user) if ok else httpx.Response(401, json={"msg": "invalid JWT"})
        if path == "/auth/v1/logout":
            return httpx.Response(204)
        return httpx.Response(404)


def auth_with(fake: FakeGoTrue) -> SupabaseAuth:
    return SupabaseAuth(URL, KEY, client=httpx.Client(transport=httpx.MockTransport(fake)))


class TestSupabaseAuth(unittest.TestCase):
    def test_change_password(self):
        fake = FakeGoTrue()
        auth = auth_with(fake)
        me = {"id": "u-1", "login_id": "testdriver"}
        with self.assertRaises(AuthError) as cm:
            auth.change_password(me, "wrong", "new-password-1")
        self.assertEqual(cm.exception.status, 403)           # not 401: the app must not sign the driver out
        with self.assertRaises(AuthError) as cm:
            auth.change_password(me, "right-password", "short")
        self.assertEqual(cm.exception.status, 422)
        with self.assertRaises(AuthError) as cm:
            auth.change_password(me, "right-password", "right-password")
        self.assertEqual(cm.exception.status, 422)
        self.assertEqual(fake.accounts["testdriver@cara.test"], "right-password")   # nothing changed so far
        s = auth.change_password(me, "right-password", "new-password-1")
        self.assertEqual(s["access_token"], "acc")
        self.assertEqual(fake.accounts["testdriver@cara.test"], "new-password-1")
        with self.assertRaises(AuthError):
            auth.login("testdriver", "right-password")
        auth.login("testdriver", "new-password-1")

    def test_login_id_mapping(self):
        self.assertEqual(login_email(" TestDriver "), "testdriver@cara.test")
        for bad in ("", "ab", "has space", "x@y.com", "a" * 40):
            with self.assertRaises(AuthError):
                login_email(bad)

    def test_login_refresh_user(self):
        fake = FakeGoTrue()
        auth = auth_with(fake)
        s = auth.login("testdriver", "right-password")
        self.assertEqual((s["access_token"], s["user"]["login_id"]), ("acc", "testdriver"))
        self.assertGreater(s["expires_at"], time.time())
        with self.assertRaises(AuthError) as cm:
            auth.login("testdriver", "wrong")
        self.assertEqual((cm.exception.status, str(cm.exception)), (401, "Wrong login ID or password."))
        self.assertEqual(auth.refresh("ref")["access_token"], "acc")
        with self.assertRaises(AuthError):
            auth.refresh("old")
        self.assertEqual(auth.user("acc")["login_id"], "testdriver")
        n = len(fake.requests)
        auth.user("acc")                                                  # cached: no second call to Supabase
        self.assertEqual(len(fake.requests), n)
        with self.assertRaises(AuthError):
            auth.user("bad")
        self.assertNotIn(KEY, str(fake.requests[-1].headers.get("authorization")))

    def test_register(self):
        auth = auth_with(FakeGoTrue())
        s = auth.register("New.Driver", "long-enough")
        self.assertEqual(s["user"]["login_id"], "new.driver")
        self.assertEqual(auth.login("new.driver", "long-enough")["user"]["login_id"], "new.driver")
        cases = [("testdriver", "long-enough", 409), ("ab", "long-enough", 422), ("bad id", "long-enough", 422),
                 ("okay_id", "short", 422), ("okay_id", "x" * 73, 422)]
        for lid, pw, status in cases:
            with self.assertRaises(AuthError) as cm:
                auth.register(lid, pw)
            self.assertEqual(cm.exception.status, status, (lid, cm.exception))

    def test_rate_limiter(self):
        from app.auth import RateLimiter
        rl = RateLimiter(2, 60)
        self.assertEqual([rl.hit("a"), rl.hit("a"), rl.hit("a"), rl.hit("b")], [True, True, False, True])

    def test_disabled(self):
        with self.assertRaises(AuthError) as cm:
            SupabaseAuth(None, None).login("testdriver", "x")
        self.assertEqual(cm.exception.status, 503)


class TestAvatarAndSettings(unittest.TestCase):
    def test_accepts_real_images(self):
        for raw, mime in ((PNG, "image/png"), (JPEG, "image/jpeg"), (WEBP, "image/webp")):
            self.assertTrue(profiles.check_avatar(data_url(raw, mime)).startswith(f"data:{mime};base64,"))

    def test_rejects_bad_images(self):
        bad = [
            "data:image/svg+xml;base64," + base64.b64encode(b"<svg onload=alert(1)>").decode(),   # SVG refused
            data_url(b"hello", "image/png"),                                                    # wrong bytes
            data_url(PNG, "image/jpeg"),                                                        # label lies
            "data:image/png;base64,@@@",                                                        # not base64
            "https://example.com/me.png",                                                       # not a data URL
            data_url(b"\xff\xd8\xff" + b"\x00" * (profiles.AVATAR_MAX_BYTES + 1), "image/jpeg"),  # too big
        ]
        for d in bad:
            with self.assertRaises(ValueError):
                profiles.check_avatar(d)

    def test_settings_ranges(self):
        self.assertEqual(profiles.ProfileSettings().voice_rate, 0.95)
        for bad in ({"voice_rate": 3}, {"notify_min_priority": 0}, {"unknown": 1}):
            with self.assertRaises(ValueError):
                profiles.ProfileSettings(**bad)

    def test_public_profile_drops_unknown_settings(self):
        p = profiles.public_profile({"settings": {"voice_rate": 1.2, "old_key": True}}, {"id": "u", "login_id": "x"})
        self.assertEqual(p["settings"]["voice_rate"], 1.2)
        self.assertNotIn("old_key", p["settings"])


class TestInsights(unittest.TestCase):
    def test_empty(self):
        d = profiles.insights([], 30)
        self.assertEqual((d["count"], d["points"], d["vhs"]), (0, [], None))
        self.assertEqual(sum(d["recommendations"].values()), 0)

    def test_summary(self):
        rows = [{"id": str(i), "created_at": f"2026-12-0{1 + i // 2}T10:00:0{i}Z", "priority": p, "recommendation": rec,
                 "vhs": v, "ers": e, "reported_mood": m, "is_demo": i % 2 == 0,
                 "components": {"battery": {"health": 80 + i}, "tires": {"health": 30}}, "env_weather": "Rain"}
                for i, (p, rec, v, e, m) in enumerate([(5, "Safe Driving", 90, 20, "Happy"), (3, "Slow Down", 80, 70, "Normal"),
                                                       (2, "Take Rest", 70, 30, "Tired"), (4, "Vehicle Service", 50, 10, "Normal")])]
        d = profiles.insights(rows, 30, now=datetime(2026, 12, 9, tzinfo=timezone.utc))
        self.assertEqual(d["count"], 4)
        self.assertEqual(d["demo_count"], 2)
        self.assertEqual(d["recommendations"]["Slow Down"], 1)
        self.assertEqual(d["vhs"], {"mean": 72.5, "min": 50.0, "max": 90.0, "latest": 50.0, "change_halves": -25.0})
        self.assertEqual(d["ers"]["high_risk_share"], 0.25)
        self.assertEqual(d["components"]["tires"], {"mean": 30.0, "min": 30.0, "n": 4})
        self.assertEqual([x["date"] for x in d["daily"]], ["2026-12-01", "2026-12-02"])
        self.assertEqual(d["daily"][1]["most_urgent_priority"], 2)
        self.assertEqual(d["most_urgent"]["recommendation"], "Take Rest")
        self.assertEqual(d["moods"], {"Normal": 2, "Happy": 1, "Tired": 1})
        self.assertEqual(len(d["points"]), 4)


class TestAccountApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.client = cls.ctx.__enter__()
        cls.original = (app.state.store, app.state.auth)

    @classmethod
    def tearDownClass(cls):
        app.state.store, app.state.auth = cls.original
        cls.ctx.__exit__(None, None, None)

    def setUp(self):
        self.fake = FakeSupabase()
        app.state.store = store_with(self.fake)
        app.state.auth = FakeAuth()

    def test_login_routes(self):
        app.state.auth = auth_with(FakeGoTrue())
        r = self.client.post("/auth/login", json={"login_id": "testdriver", "password": "right-password"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["user"]["login_id"], "testdriver")
        r = self.client.post("/auth/login", json={"login_id": "testdriver", "password": "nope"})
        self.assertEqual((r.status_code, r.json()["detail"]), (401, "Wrong login ID or password."))
        self.assertEqual(self.client.post("/auth/login", json={"login_id": "x"}).status_code, 422)
        self.assertEqual(self.client.post("/auth/refresh", json={"refresh_token": "ref"}).status_code, 200)
        self.assertEqual(self.client.post("/auth/refresh", json={"refresh_token": "old"}).status_code, 401)
        self.assertEqual(self.client.get("/me", headers={"Authorization": "Bearer acc"}).json()["login_id"], "testdriver")
        self.assertEqual(self.client.post("/auth/logout", headers={"Authorization": "Bearer acc"}).json(), {"signed_out": True})

    def test_register_route(self):
        import app.main as m
        app.state.auth = auth_with(FakeGoTrue())
        m.SIGNUP_LIMIT.__init__(limit=3, window_s=600)                 # fresh limiter for this test
        r = self.client.post("/auth/register", json={"login_id": "asha_k", "password": "long-enough",
                                                     "display_name": "  Asha  "})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["user"]["login_id"], "asha_k")
        self.assertEqual(self.fake.profiles["u-new"]["display_name"], "Asha")          # profile created with the name
        r = self.client.post("/auth/register", json={"login_id": "testdriver", "password": "long-enough"})
        self.assertEqual((r.status_code, r.json()["detail"]), (409, "That login ID is already taken. Choose another one."))
        self.assertEqual(self.client.post("/auth/register", json={"login_id": "zz", "password": "long-enough"}).status_code, 422)
        self.assertEqual(self.client.post("/auth/register", json={"login_id": "ok_id", "password": "short"}).status_code, 422)
        # invalid inputs are refused by validation before they count; 2 attempts counted so far
        self.assertEqual(self.client.post("/auth/register", json={"login_id": "another1", "password": "long-enough"}).status_code, 201)
        r = self.client.post("/auth/register", json={"login_id": "another2", "password": "long-enough"})
        self.assertEqual(r.status_code, 429)                                           # 3 attempts per window used up
        m.SIGNUP_LIMIT.__init__(limit=5, window_s=600)

    def test_change_password_route(self):
        app.state.auth = auth_with(FakeGoTrue())
        H = {"Authorization": "Bearer acc"}
        body = {"current_password": "right-password", "new_password": "brand-new-pass"}
        self.assertEqual(self.client.post("/me/password", json=body).status_code, 401)          # signed in only
        r = self.client.post("/me/password", headers=H, json={**body, "current_password": "nope"})
        self.assertEqual((r.status_code, r.json()["detail"]), (403, "Your current password is not right."))
        self.assertEqual(self.client.post("/me/password", headers=H, json={**body, "new_password": "short"}).status_code, 422)
        r = self.client.post("/me/password", headers=H, json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["user"]["login_id"], "testdriver")
        self.assertEqual(self.client.post("/auth/login", json={"login_id": "testdriver",
                                                               "password": "brand-new-pass"}).status_code, 200)

    def test_profile_needs_sign_in(self):
        self.assertEqual(self.client.get("/me").status_code, 401)
        self.assertEqual(self.client.put("/me", json={"display_name": "x"}).status_code, 401)
        self.assertEqual(self.client.put("/me/avatar", json={"data_url": data_url(PNG)}).status_code, 401)
        self.assertEqual(self.client.get("/insights").status_code, 401)

    def test_profile_defaults_update_and_isolation(self):
        me = self.client.get("/me", headers=A).json()
        self.assertEqual((me["login_id"], me["stored"], me["avatar_data_url"]), ("driver_a", False, None))
        self.assertEqual(me["settings"], profiles.ProfileSettings().model_dump())
        r = self.client.put("/me", headers=A, json={"display_name": "  Asha   K ", "vehicle_name": "My EV",
                                                    "settings": {"voice_rate": 0.8, "auto_save": False}})
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["display_name"], r.json()["settings"]["voice_rate"], r.json()["settings"]["auto_save"]),
                         ("Asha K", 0.8, False))
        # leaving fields out keeps them
        r = self.client.put("/me", headers=A, json={"vehicle_name": "Other EV"})
        self.assertEqual((r.json()["display_name"], r.json()["vehicle_name"]), ("Asha K", "Other EV"))
        self.assertEqual(self.client.get("/me", headers=B).json()["display_name"], "")         # B unaffected
        for bad in ({"display_name": "x" * 61}, {"settings": {"voice_rate": 9}}, {"login_id": "hijack"}):
            self.assertEqual(self.client.put("/me", headers=A, json=bad).status_code, 422)

    def test_avatar_upload_and_remove(self):
        r = self.client.put("/me/avatar", headers=A, json={"data_url": data_url(PNG)})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["avatar_data_url"].startswith("data:image/png;base64,"))
        self.assertEqual(self.client.get("/me", headers=A).json()["avatar_data_url"], r.json()["avatar_data_url"])
        self.assertIsNone(self.client.get("/me", headers=B).json()["avatar_data_url"])
        r = self.client.put("/me/avatar", headers=A, json={"data_url": data_url(b"<svg/>", "image/svg+xml")})
        self.assertEqual(r.status_code, 422)
        self.assertIsNone(self.client.delete("/me/avatar", headers=A).json()["avatar_data_url"])

    def test_insights_from_own_history(self):
        self.assertEqual(self.client.get("/insights", headers=A).json()["count"], 0)
        for _ in range(2):
            self.client.post("/assess", params={"store": True}, json=assess_body(), headers=A)
        self.client.post("/assess", params={"store": True}, json=assess_body(), headers=B)
        self.client.post("/assess", params={"store": True}, json=assess_body())                  # anonymous
        d = self.client.get("/insights", headers=A, params={"days": 7}).json()
        self.assertEqual((d["count"], d["recommendations"]["Take Rest"]), (2, 2))
        self.assertEqual(set(d["components"]), {"battery", "brakes", "engine", "tires"})
        self.assertEqual(self.client.get("/insights", headers=A, params={"days": 0}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
