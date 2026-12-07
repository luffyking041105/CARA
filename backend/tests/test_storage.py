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
    """Minimal PostgREST imitation for table assessments; records every request."""

    def __init__(self, fail: int | None = None):
        self.rows, self.requests, self.fail = [], [], fail

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            return httpx.Response(self.fail, json={"message": "permission denied for table assessments"})
        if request.method == "POST":
            row = {**json.loads(request.content), "id": str(uuid.uuid4()), "created_at": "2026-12-07T12:00:00Z"}
            self.rows.append(row)
            return httpx.Response(201, json=[{"id": row["id"]}])
        params = dict(request.url.params)
        rows = list(reversed(self.rows))
        if "id" in params:
            rows = [r for r in rows if f"eq.{r['id']}" == params["id"]]
        return httpx.Response(200, json=rows[: int(params.get("limit", 100))])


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
        cls.original = app.state.store

    @classmethod
    def tearDownClass(cls):
        app.state.store = cls.original
        cls.ctx.__exit__(None, None, None)

    def test_not_configured(self):
        app.state.store = SupabaseStore(None, None)
        r = self.client.post("/assess", params={"store": True}, json=assess_body())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["storage"], {"stored": False, "reason": "storage not configured on the server"})
        self.assertEqual(self.client.get("/assessments").status_code, 503)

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
        self.assertEqual(self.client.get("/assessments").json()[0]["id"], st["id"])
        self.assertEqual(self.client.get(f"/assessments/{st['id']}").json()["recommendation"], "Take Rest")
        self.assertEqual(self.client.get(f"/assessments/{uuid.uuid4()}").status_code, 404)
        self.assertEqual(self.client.get("/assessments/not-a-uuid").status_code, 422)

    def test_storage_failure_does_not_block_assessment(self):
        app.state.store = store_with(FakeSupabase(fail=500))
        r = self.client.post("/assess", params={"store": True}, json=assess_body())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["decision"]["recommendation"], "Take Rest")
        self.assertFalse(r.json()["storage"]["stored"])
        self.assertNotIn(KEY, r.text)
        self.assertEqual(self.client.get("/assessments").status_code, 502)


if __name__ == "__main__":
    unittest.main()
