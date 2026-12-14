"""Integration checks using the persisted index and no external calls."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import app


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app, base_url="http://127.0.0.1:8766")

    def test_local_search_scopes_both_rankings(self):
        payload = {"mode": "search", "question": "ERR_PG_REPLICA_LAG"}
        with patch("ask.call_gemini", side_effect=AssertionError("Search must stay local")):
            result = self.client.post("/api/query", json=payload).json()
            self.assertEqual([h["page"] for h in result["hits"]], [22])
            scoped = self.client.post("/api/query", json={**payload, "page": 9}).json()
            self.assertEqual(scoped["hits"], [])
            scoped = self.client.post("/api/query", json={
                "mode": "search", "question": "uptime", "page": 41
            }).json()
            self.assertEqual({h["page"] for h in scoped["hits"]}, {41})

    def test_partial_identifiers_do_not_trigger_generation(self):
        with patch("ask.call_gemini", side_effect=AssertionError("Unsupported identifier")):
            for term in ["ERR_PG_REPLICA", "P9", "Severity-12"]:
                data = self.client.post("/api/query", json={"question": term}).json()
                self.assertEqual((data["answer"], data["sources"], data["hits"]), ("[not found]", [], []))

    def test_quote_is_attached_only_to_cited_passage(self):
        def generate(question, chunks):
            return {"answer": "45 seconds", "evidence": [
                {"chunk_id": chunks[0]["id"], "quote": "strictly 45 seconds"}
            ]}, {}
        with patch("ask.call_gemini", side_effect=generate):
            result = self.client.post("/api/query", json={"question": "replication lag threshold"}).json()
            cited = [hit for hit in result["hits"] if hit["quotes"]]
            self.assertEqual([hit["id"] for hit in cited], result["sources"])
            self.assertEqual(cited[0]["page"], 22)

    def test_request_and_file_boundaries(self):
        for path in ["/.env", "/storage/manifest.json", "/artifacts/chunks.json"]:
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/api/pages", headers={"origin": "https://example.org"}).status_code, 403)
        for question in [{"question": "  "}, {"question": "test", "page": 51}]:
            self.assertEqual(self.client.post("/api/query", json=question).status_code, 422)
