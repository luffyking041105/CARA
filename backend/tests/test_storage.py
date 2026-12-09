"""Supabase storage tests against a fake Supabase REST endpoint (no network, no real project needed).

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import json
import sys
import unittest
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.storage import StorageError, SupabaseStore  # noqa: E402

URL, KEY = "https://example-ref.supabase.co", "sb_secret_TEST_ONLY_not_a_real_key"
BASE = {"battery": 94, "brakes": 91, "engine": 98, "tires": 95}


class FakeSupabase:
    """Minimal PostgREST imitation for tables assessments and driver_profiles; records every request."""

    def __init__(self, fail: int | None = None):
        self.rows, self.profiles, self.requests, self.fail = [], {}, [], fail

    @staticmethod
    def _match(row: dict, key: str, cond: str) -> bool:
        if cond == "is.null":
            return row.get(key) is None
        if cond.startswith("eq."):
            return str(row.get(key)) == cond[3:]
        if cond.startswith("gte."):
            return str(row.get(key)) >= cond[4:]
        return True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            return httpx.Response(self.fail, json={"message": "permission denied for table assessments"})
        params = dict(request.url.params)
        if request.url.path.endswith("/driver_profiles"):
            if request.method == "POST":                                   # upsert on user_id
                body = json.loads(request.content)
                row = {**self.profiles.get(body["user_id"], {"created_at": "2026-12-09T10:00:00Z"}), **body}
                self.profiles[body["user_id"]] = row
                return httpx.Response(201, json=[row])
            rows = [r for r in self.profiles.values() if self._match(r, "user_id", params.get("user_id", ""))]
            return httpx.Response(200, json=rows[:1])
        if request.method == "POST":
            row = {**json.loads(request.content), "id": str(uuid.uuid4()),
                   "created_at": f"2026-12-07T12:00:{len(self.rows):02d}Z"}
            row.setdefault("user_id", None)
            self.rows.append(row)
            return httpx.Response(201, json=[{"id": row["id"]}])
        filters = {k: v for k, v in params.items() if k in ("id", "user_id", "created_at")}
        rows = [r for r in self.rows if all(self._match(r, k, v) for k, v in filters.items())]
        if request.method == "DELETE":
            self.rows = [r for r in self.rows if r not in rows]
            return httpx.Response(200, json=[{"id": r["id"]} for r in rows])
        if params.get("order", "").endswith(".desc"):
            rows = list(reversed(rows))
        if "components:snapshot->vehicle->components" in params.get("select", ""):   # JSON path columns
            rows = [{**r, "components": r["snapshot"]["vehicle"]["components"],
                     "env_weather": r["snapshot"]["environment"]["inputs"]["weather"],
                     "env_road": r["snapshot"]["environment"]["inputs"]["road"]} for r in rows]
        return httpx.Response(200, json=rows[: int(params.get("limit", 100))])


class FakeAuth:
    """Stands in for SupabaseAuth in API tests: two fixed tokens, two drivers."""
    enabled = True
    USERS = {"tok-A": {"id": "11111111-1111-1111-1111-111111111111", "login_id": "driver_a", "created_at": None},
             "tok-B": {"id": "22222222-2222-2222-2222-222222222222", "login_id": "driver_b", "created_at": None}}

    def user(self, token):
        from app.auth import AuthError
        if token not in self.USERS:
            raise AuthError("Your session has ended. Please sign in again.", 401)
        return self.USERS[token]


A = {"Authorization": "Bearer tok-A"}
B = {"Authorization": "Bearer tok-B"}


def store_with(fake: FakeSupabase) -> SupabaseStore:
    return SupabaseStore(URL, KEY, client=httpx.Client(transport=httpx.MockTransport(fake)))


def assess_body():
    return {"vehicle": {k: {"health": v, "source": "simulated"} for k, v in BASE.items()},
            "driver": {"reported_mood": "Tired"},
            "environment": {"weather": "Rain", "road": "Wet", "traffic_density": 0.42, "visibility_km": 7.5},
            "driver_mode": "reported"}


class TestStore(unittest.TestCase):
    def test_disabled_without_config(self):
        s = SupabaseStore(None, None)
        self.assertFalse(s.enabled)
        with self.assertRaises(StorageError):
            s.recent()

    def test_rejects_plain_http(self):
        with self.assertRaises(ValueError):
            SupabaseStore("http://example.com", KEY)

    def test_headers_secret_key(self):
        fake = FakeSupabase()
        store_with(fake).recent(5)
        h = fake.requests[0].headers
        self.assertEqual(h["apikey"], KEY)
        self.assertNotIn("authorization", h)          # sb_secret_ keys are not JWTs
        self.assertEqual(fake.requests[0].url.path, "/rest/v1/assessments")

    def test_error_message_has_no_key(self):
        with self.assertRaises(StorageError) as cm:
            store_with(FakeSupabase(fail=401)).recent()
        self.assertNotIn(KEY, str(cm.exception))
        self.assertIn("401", str(cm.exception))

    def test_unreachable(self):
        def boom(_):
            raise httpx.ConnectError("no route")
        s = SupabaseStore(URL, KEY, client=httpx.Client(transport=httpx.MockTransport(boom)))
        with self.assertRaises(StorageError):
            s.recent()


class TestApiStorage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.client = cls.ctx.__enter__()
        cls.original, cls.original_auth = app.state.store, app.state.auth
        app.state.auth = FakeAuth()

    @classmethod
    def tearDownClass(cls):
        app.state.store, app.state.auth = cls.original, cls.original_auth
        cls.ctx.__exit__(None, None, None)

    def test_not_configured(self):
        app.state.store = SupabaseStore(None, None)
        r = self.client.post("/assess", params={"store": True}, json=assess_body())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["storage"], {"stored": False, "reason": "storage not configured on the server"})
        self.assertEqual(self.client.get("/assessments", headers=A).status_code, 503)

    def test_store_and_read_back(self):
        fake = FakeSupabase()
        app.state.store = store_with(fake)
        r = self.client.post("/assess", json=assess_body())                       # store not requested
        self.assertFalse(r.json()["storage"]["stored"])
        r = self.client.post("/assess", params={"store": True}, json=assess_body())
        st = r.json()["storage"]
        self.assertTrue(st["stored"])
        row = fake.rows[0]
        self.assertEqual((row["recommendation"], row["priority"], row["reported_mood"], row["is_demo"]),
                         ("Take Rest", 2, "Tired", False))
        self.assertEqual(row["vhs"], 94.3)
        self.assertIn("instructions_for_llm", row["explanation_facts"])
        self.assertIsNone(row["user_id"])                                         # anonymous: no owner
        # history needs sign-in, and a driver only sees their own rows
        self.assertEqual(self.client.get("/assessments").status_code, 401)
        self.assertEqual(self.client.get("/assessments", headers={"Authorization": "Bearer nope"}).status_code, 401)
        self.assertEqual(self.client.get("/assessments", headers=A).json(), [])
        r = self.client.post("/assess", params={"store": True}, json=assess_body(), headers=A)
        st = r.json()["storage"]
        self.assertEqual((st["stored"], st["owner"]), (True, "driver_a"))
        self.assertEqual(fake.rows[-1]["user_id"], FakeAuth.USERS["tok-A"]["id"])
        self.assertEqual([x["id"] for x in self.client.get("/assessments", headers=A).json()], [st["id"]])
        self.assertEqual(self.client.get("/assessments", headers=B).json(), [])
        self.assertEqual(self.client.get(f"/assessments/{st['id']}", headers=A).json()["recommendation"], "Take Rest")
        self.assertEqual(self.client.get(f"/assessments/{st['id']}", headers=B).status_code, 404)   # not B's row
        self.assertEqual(self.client.get(f"/assessments/{uuid.uuid4()}", headers=A).status_code, 404)
        self.assertEqual(self.client.get("/assessments/not-a-uuid", headers=A).status_code, 422)
        # clearing deletes only the caller's rows
        self.assertEqual(self.client.delete("/assessments", headers=B).json(), {"deleted": 0})
        self.assertEqual(self.client.delete("/assessments", headers=A).json(), {"deleted": 1})
        self.assertEqual(len(fake.rows), 1)                                        # the anonymous row is kept

    def test_storage_failure_does_not_block_assessment(self):
        app.state.store = store_with(FakeSupabase(fail=500))
        r = self.client.post("/assess", params={"store": True}, json=assess_body())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["decision"]["recommendation"], "Take Rest")
        self.assertFalse(r.json()["storage"]["stored"])
        self.assertNotIn(KEY, r.text)
        self.assertEqual(self.client.get("/assessments", headers=A).status_code, 502)


if __name__ == "__main__":
    unittest.main()
