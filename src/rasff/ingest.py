"""Extract: pull RASFF notifications into append-only raw JSONL files.

Raw files are never edited. Each detail record is stored exactly as the API
returned it, except for fields that hold personal data (contact persons), which
are dropped before anything touches disk.

Incremental logic: a notification is (re)fetched when it is new, or when its
summary's validation date is newer than what we stored. Stop paging once a
whole page holds nothing new (results come newest first), unless --full.
"""
from __future__ import annotations

import argparse
import gzip
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from .client import RasffClient

log = logging.getLogger("ingest")

RAW_DIR = Path("data/raw")
STATE_FILE = Path("data/state/seen.json")
RUNS_FILE = Path("data/state/runs.jsonl")  # one line per run: what it did, for the health page
PII_FIELDS = ("additionalInformations",)  # contact person names and e-mails
MAX_FAILED = 50  # more than this in one run means the API is down, not one bad record


def strip_pii(record: dict) -> dict:
    return {k: v for k, v in record.items() if k not in PII_FIELDS}


def load_state() -> dict[str, str]:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}


def save_state(state: dict[str, str]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE_FILE)


def log_run(entry: dict) -> None:
    RUNS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with RUNS_FILE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def run(full: bool = False, max_pages: int | None = None, per_page: int = 100,
        max_new: int | None = None, max_minutes: float | None = None,
        client: RasffClient | None = None) -> int:
    client = client or RasffClient()
    state = load_state()
    run_ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RAW_DIR / f"details_{run_ts}.jsonl.gz"

    fetched = 0
    failed: list[str] = []
    stopped = "complete"
    started = datetime.now(timezone.utc)
    try:
        deadline = time.monotonic() + max_minutes * 60 if max_minutes else None
        stale_in_page = 0
        with gzip.open(out_path, "wt", encoding="utf-8") as out:
            for i, summary in enumerate(client.iter_summaries(per_page, max_pages)):
                nid = str(summary["notifId"])
                stamp = summary.get("ecValidationDate") or ""
                if state.get(nid) == stamp:
                    stale_in_page += 1
                else:
                    try:
                        detail = strip_pii(client.detail(int(nid)))
                    except requests.RequestException as exc:
                        # RASFF returns a permanent 500 for a few records. Skip it and
                        # leave it out of the state file, so the next run tries again.
                        failed.append(nid)
                        log.warning("skipping %s after retries: %s", nid, exc)
                        if len(failed) > MAX_FAILED:
                            raise RuntimeError(f"{len(failed)} detail fetches failed; RASFF looks down") from exc
                        continue
                    detail["_ingested_at"] = run_ts
                    detail["_summary"] = summary  # keeps originCountries list as shown in search
                    out.write(json.dumps(detail, ensure_ascii=False) + "\n")
                    state[nid] = stamp
                    fetched += 1
                    if fetched % 200 == 0:
                        out.flush()  # records reach disk before the state says we have them
                        save_state(state)
                        log.info("fetched %s details", fetched)
                    if max_new and fetched >= max_new:
                        log.info("reached --max-new %s; the next run continues", max_new)
                        stopped = "max_new"
                        break
                    if deadline and time.monotonic() > deadline:
                        log.info("reached --max-minutes %s; the next run continues", max_minutes)
                        stopped = "max_minutes"
                        break
                # end of a page: stop early on incremental runs when nothing on it was new
                if (i + 1) % per_page == 0:
                    if not full and stale_in_page == per_page:
                        log.info("page fully up to date; stopping")
                        break
                    stale_in_page = 0

    except BaseException:
        stopped = "error"
        raise
    finally:
        save_state(state)  # the raw file is closed by now, so every record in the state is on disk
        log_run({"started_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "finished_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "fetched": fetched, "failed": len(failed), "stopped": stopped})
    if fetched == 0:
        out_path.unlink()
    if failed:
        log.warning("%s notifications could not be fetched and will be retried: %s",
                    len(failed), ", ".join(failed[:20]))
    log.info("done: %s new or updated notifications -> %s", fetched, out_path if fetched else "-")
    return fetched


def main() -> None:
    p = argparse.ArgumentParser(description="Ingest RASFF Window notifications")
    p.add_argument("--full", action="store_true", help="walk every page, not just new ones")
    p.add_argument("--max-pages", type=int, default=None, help="limit pages (for testing)")
    p.add_argument("--max-new", type=int, default=None,
                   help="stop after this many detail fetches (lets CI backfill over several runs)")
    p.add_argument("--max-minutes", type=float, default=None,
                   help="stop fetching after this many minutes, so later steps still fit the CI time limit")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(full=args.full, max_pages=args.max_pages, max_new=args.max_new, max_minutes=args.max_minutes)


if __name__ == "__main__":
    main()
