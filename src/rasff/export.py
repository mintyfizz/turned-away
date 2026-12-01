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
        "product_category", "hazard", "substance",
        "notifying_country", "notifying_iso", "fate", "risk", "basis")


def run(db_path: Path = DB_PATH, out: Path = OUT) -> dict:
    con = duckdb.connect(str(db_path), read_only=True)
    rows = con.execute("""
        select o.notification_id, o.reference, strftime(o.validated_date, '%Y-%m-%d') as d,
               o.classification, o.origin_country, o.origin_iso,
               coalesce(o.african_region, '') as african_region,
               coalesce(o.product_category, 'unknown') as product_category,
               coalesce(o.main_hazard_type, 'documentation / other') as hazard,
               coalesce(o.main_substance, '') as substance,
               coalesce(n.notifying_country, '') as notifying_country,
               coalesce(n.notifying_country_iso, '') as notifying_iso,
               n.fate, coalesce(n.risk_decision, 'not stated') as risk,
               coalesce(n.basis, 'not stated') as basis,
               o.max_times_over_limit as x, o.product_name
        from marts.fct_notification_origins o
        join marts.fct_notifications n using (notification_id)
        where o.validated_date is not null
        order by o.validated_date desc, o.notification_id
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
    # ISO 3166 numeric codes let the browser match countries to the world map.
    # Northern Ireland (XI) is drawn as part of the UK.
    iso_numeric = dict(con.execute("select iso2, iso_numeric from ref.iso_countries").fetchall())
    iso_numeric["XI"] = iso_numeric.get("GB")
    con.close()

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_notifications": n_notifications,
        "columns": ["id", "reference", "date", *DIMS, "x", "product"],
        "lookups": lookups,
        "rows": encoded,
        "parse_quality": [dict(zip(("status", "unit_family", "findings", "pct"), p)) for p in parse],
        "suspect_ratios": {"flagged": suspect[0], "compared": suspect[1]},
        "iso_numeric": {k: (f"{int(v):03d}" if v not in (None, "") else None)
                        for k, v in iso_numeric.items()},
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
