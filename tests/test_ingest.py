"""Ingestion logic against a fake API (no network)."""
import gzip
import json

from rasff import ingest


class FakeClient:
    def __init__(self, n=250, per_page=100):
        self.items = [{"notifId": 1000 - i, "ecValidationDate": f"01-01-2026 00:00:{i % 60:02d}"}
                      for i in range(n)]
        self.detail_calls = 0

    def iter_summaries(self, per_page=100, max_pages=None):
        yield from self.items

    def detail(self, nid):
        self.detail_calls += 1
        return {"id": nid, "subject": "x", "additionalInformations": [{"contactPerson": "Jane Doe jane@x.eu"}]}


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(ingest, "STATE_FILE", tmp_path / "state" / "seen.json")


def test_first_run_fetches_all_and_strips_pii(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    c = FakeClient()
    assert ingest.run(client=c) == 250
    files = list((tmp_path / "raw").glob("*.jsonl.gz"))
    rows = [json.loads(l) for l in gzip.open(files[0], "rt")]
    assert len(rows) == 250
    assert all("additionalInformations" not in r for r in rows)


def test_second_run_fetches_nothing_and_stops_early(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    ingest.run(client=FakeClient())
    c = FakeClient()
    assert ingest.run(client=c) == 0
    assert c.detail_calls == 0


def test_max_new_then_resume_with_full(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    assert ingest.run(client=FakeClient(), max_new=120) == 120
    # an incremental run would stop at the first up-to-date page; --full continues the backfill
    assert ingest.run(client=FakeClient(), full=True) == 130
