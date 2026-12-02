"""Health check: fail loudly when the data stops moving.

Run after a refresh. Exits non-zero (so the workflow fails and opens an issue)
when the newest notification is older than --max-age-days, or when the last
ingest run ended in an error. RASFF does not publish at weekends, so the
default allows four days.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import duckdb

DB_PATH = Path("data/warehouse.duckdb")
RUNS_FILE = Path("data/state/runs.jsonl")


def check(max_age_days: int = 4, db_path: Path = DB_PATH, runs_file: Path = RUNS_FILE,
          today: date | None = None) -> list[str]:
    problems = []
    con = duckdb.connect(str(db_path), read_only=True)
    newest = con.execute("select max(validated_date) from staging.stg_notifications").fetchone()[0]
    con.close()
    today = today or date.today()
    if newest is None:
        problems.append("the warehouse has no notifications")
    elif (today - newest).days > max_age_days:
        problems.append(f"newest notification is from {newest}, {(today - newest).days} days ago "
                        f"(limit {max_age_days})")
    if runs_file.exists():
        lines = runs_file.read_text().strip().splitlines()
        if lines and json.loads(lines[-1]).get("stopped") == "error":
            problems.append(f"the last ingest run ended in an error: {lines[-1]}")
    return problems


def main() -> None:
    p = argparse.ArgumentParser(description="Fail when the RASFF data is stale")
    p.add_argument("--max-age-days", type=int, default=4)
    args = p.parse_args()
    problems = check(args.max_age_days)
    for msg in problems:
        print(f"::error::{msg}")
    if problems:
        sys.exit(1)
    print("healthy")


if __name__ == "__main__":
    main()
