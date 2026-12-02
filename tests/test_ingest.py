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
    monkeypatch.setattr(ingest, "RUNS_FILE", tmp_path / "state" / "runs.jsonl")


def test_first_run_fetches_all_and_strips_pii(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    c = FakeClient()
    assert ingest.run(client=c) == 250
    files = list((tmp_path / "raw").glob("*.jsonl.gz"))
    rows = [json.loads(line) for line in gzip.open(files[0], "rt")]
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


class FlakyClient(FakeClient):
    """RASFF returns a permanent 500 for some records."""
    def __init__(self, bad=(995, 990), **kw):
        super().__init__(**kw)
        self.bad = set(bad)

    def detail(self, nid):
        if nid in self.bad:
            import requests
            raise requests.HTTPError(f"500 from .../{nid}/en/")
        return super().detail(nid)


def test_a_broken_record_is_skipped_and_retried_next_run(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    assert ingest.run(client=FlakyClient(), full=True) == 248
    # the two failures were not marked as seen, so a later run picks them up
    assert ingest.run(client=FakeClient(), full=True) == 2


def test_many_failures_abort_the_run(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    import pytest
    with pytest.raises(RuntimeError):
        ingest.run(client=FlakyClient(bad=range(900, 1001)), full=True)


def test_load_survives_a_truncated_raw_file(tmp_path):
    from rasff import load
    raw = tmp_path / "raw"
    raw.mkdir()
    good = [json.dumps({"id": i, "subject": "x"}) + "\n" for i in range(50)]
    data = gzip.compress("".join(good).encode())
    (raw / "details_1.jsonl.gz").write_bytes(data[: len(data) - 12])  # cut off like a killed run
    ids = [r["id"] for r in load.iter_latest_records(raw)]
    assert ids and ids == list(range(len(ids)))


def test_max_minutes_stops_cleanly_and_resumes(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    clock = iter(range(0, 10_000, 30))  # every call to monotonic() advances 30 s
    monkeypatch.setattr(ingest.time, "monotonic", lambda: next(clock))
    got = ingest.run(client=FakeClient(), full=True, max_minutes=1)
    assert 0 < got < 250
    monkeypatch.setattr(ingest.time, "monotonic", lambda: 0)
    assert ingest.run(client=FakeClient(), full=True) == 250 - got


def test_every_run_is_logged_even_when_it_fails(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    ingest.run(client=FakeClient(), max_new=50)
    import pytest
    with pytest.raises(RuntimeError):
        ingest.run(client=FlakyClient(bad=range(900, 1001)), full=True)
    runs = [json.loads(line) for line in (tmp_path / "state" / "runs.jsonl").read_text().splitlines()]
    assert [r["stopped"] for r in runs] == ["max_new", "error"]
    assert runs[0]["fetched"] == 50 and runs[1]["failed"] > 50
