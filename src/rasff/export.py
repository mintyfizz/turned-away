"""Export: write the dashboard's data file (site/data.json) from the dbt marts.

One row per (notification, origin country), dictionary-encoded so the file
stays small: repeated strings live once in a lookup list and rows hold indexes.
The dashboard does all filtering and counting in the browser.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import duckdb

log = logging.getLogger("export")
DB_PATH = Path("data/warehouse.duckdb")
OUT = Path("site/data.json")

DIMS = ("classification", "origin_country", "origin_iso", "african_region",
        "product_category", "hazard", "substance")


def run(db_path: Path = DB_PATH, out: Path = OUT) -> dict:
    con = duckdb.connect(str(db_path), read_only=True)
    rows = con.execute("""
        select notification_id, reference, strftime(validated_date, '%Y-%m-%d') as d,
               classification, origin_country, origin_iso,
               coalesce(african_region, '') as african_region,
               coalesce(product_category, 'unknown') as product_category,
               coalesce(main_hazard_type, 'documentation / other') as hazard,
               coalesce(main_substance, '') as substance,
               max_times_over_limit as x, product_name
        from marts.fct_notification_origins
        where validated_date is not null
        order by validated_date desc, notification_id
    """).fetchall()
    cols = ["notification_id", "reference", "d", *DIMS, "x", "product_name"]

    lookups: dict[str, list[str]] = {k: [] for k in DIMS}
    index: dict[str, dict[str, int]] = {k: {} for k in DIMS}

    def enc(dim: str, value: str) -> int:
        if value not in index[dim]:
            index[dim][value] = len(lookups[dim])
            lookups[dim].append(value)
        return index[dim][value]

    encoded = []
    for r in rows:
        rec = dict(zip(cols, r))
        encoded.append([
            rec["notification_id"], rec["reference"], rec["d"],
            *(enc(k, rec[k] or "") for k in DIMS),
            rec["x"], (rec["product_name"] or "")[:120],
        ])

    parse = con.execute("select result_status, unit_family, findings, pct "
                    "from marts.mart_parse_quality").fetchall()
    suspect = con.execute("select count(*) filter (where is_ratio_suspect), "
                      "count(*) filter (where times_over_limit is not null) "
                      "from marts.fct_findings").fetchone()
    n_notifications = con.execute("select count(*) from staging.stg_notifications").fetchone()[0]
    con.close()

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_notifications": n_notifications,
        "columns": ["id", "reference", "date", *DIMS, "x", "product"],
        "lookups": lookups,
        "rows": encoded,
        "parse_quality": [dict(zip(("status", "unit_family", "findings", "pct"), p)) for p in parse],
        "suspect_ratios": {"flagged": suspect[0], "compared": suspect[1]},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    log.info("wrote %s rows to %s (%.1f MB)", len(encoded), out, out.stat().st_size / 1e6)
    return payload


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()


if __name__ == "__main__":
    main()
