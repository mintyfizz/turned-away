"""Load: flatten raw JSONL into DuckDB tables, parsing lab results on the way.

Tables written to schema `raw` (rebuilt each run from the raw files, so the
raw files stay the single source of truth):
    notifications   one row per notification (latest version wins)
    findings        one row per hazard finding, with parsed numeric columns
    country_flags   one row per (notification, country, role)
    measures        one row per action taken
    parse_issues    every value or unit the parser could not handle
"""
from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path

import duckdb

from .parse import parse_unit, parse_value

log = logging.getLogger("load")
RAW_DIR = Path("data/raw")
DB_PATH = Path("data/warehouse.duckdb")
# Keep every date as the exact text RASFF sent; dbt parses it with an explicit
# day-first format. (Auto-detection could read 03-11 as March 11.)
_NO_DATES = "%Y%m%d-never-matches"


def _desc(obj, key="description"):
    return obj.get(key) if isinstance(obj, dict) else None


def iter_latest_records(raw_dir: Path = RAW_DIR):
    """Latest version of each notification across all raw files."""
    latest: dict[int, dict] = {}
    for path in sorted(raw_dir.glob("*.jsonl.gz")):  # file names sort by run time
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                for line in fh:
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:  # half-written last line of a killed run
                        log.warning("skipping a truncated line in %s", path.name)
                        continue
                    latest[rec["id"]] = rec
        except (EOFError, gzip.BadGzipFile, OSError) as exc:
            # a run that was killed mid-write leaves a gzip without its end marker;
            # everything read up to that point is still good
            log.warning("%s ends early (%s); kept the records before that", path.name, exc)
    return latest.values()


def flatten(rec: dict):
    nid = rec["id"]
    product = rec.get("product") or {}
    summary = rec.get("_summary") or {}
    notif = {
        "notification_id": nid,
        "reference": rec.get("reference"),
        "subject": rec.get("subject"),
        "validated_at_raw": rec.get("ecValidationDate"),
        "last_update_raw": rec.get("lastUpdate"),
        "classification": _desc(rec.get("notificationClassification")),
        "basis": _desc(rec.get("notificationBasis")),
        "product_type": _desc(rec.get("productType")),
        "product_name": product.get("description"),
        "product_category": _desc(product.get("productCategory")),
        "risk_decision": (rec.get("risk") or {}).get("riskDecision"),
        "distribution_status": _desc(product.get("distributionStatus")),
        "status": rec.get("notificationStatus"),
        "notifying_country_iso": (summary.get("notifyingCountry") or {}).get("isoCode"),
        "ingested_at": rec.get("_ingested_at"),
    }

    findings, issues = [], []
    for i, f in enumerate(product.get("findings") or []):
        cat = f.get("findingCatalogue") or {}
        val = parse_value(f.get("analyticalResult"))
        lim = parse_value(f.get("maxPermittedLvlQuantities"))
        unit = parse_unit(f.get("unit"), f.get("analyticalResult"))
        lim_unit = parse_unit(f.get("maxPermittedLvlUnit"), f.get("maxPermittedLvlQuantities"))
        findings.append({
            "notification_id": nid,
            "finding_seq": i,
            "finding_label": (f.get("name") or "").strip(),
            "substance": (cat.get("substanceNaf") or "").strip() or None,
            "hazard_type": cat.get("afType") or cat.get("findingType"),
            "definition": cat.get("definition"),
            "is_analytical": cat.get("isAnaliticalFinding"),
            "result_raw": f.get("analyticalResult"),
            "result_status": val.status,
            "result_max": val.value_max,
            "result_n_samples": len(val.values) or None,
            "result_uncertainty": val.uncertainty,
            "result_censor": val.censor,
            "result_qualitative": val.qualitative,
            "result_flags": ",".join(val.flags) or None,
            "unit_raw": f.get("unit"),
            "unit": unit.unit,
            "unit_family": unit.family,
            "unit_to_mg_per_kg": unit.to_mg_per_kg,
            "limit_raw": f.get("maxPermittedLvlQuantities"),
            "limit_status": lim.status,
            "limit_max": lim.value_max,
            "limit_unit_raw": f.get("maxPermittedLvlUnit"),
            "limit_unit": lim_unit.unit,
            "limit_unit_to_mg_per_kg": lim_unit.to_mg_per_kg,
            "sampling_date_raw": f.get("samplingDate"),
            "legislation_ref": (f.get("legislationCatalogue") or {}).get("reference") or None,
        })
        for field, parsed, raw in (("result", val, f.get("analyticalResult")),
                                   ("limit", lim, f.get("maxPermittedLvlQuantities"))):
            if parsed.status == "unparsed" or "ambiguous_separator" in parsed.flags:
                issues.append({"notification_id": nid, "finding_seq": i, "field": field,
                               "raw_value": raw, "issue": ",".join(parsed.flags)})
        if unit.family == "other":
            issues.append({"notification_id": nid, "finding_seq": i, "field": "unit",
                           "raw_value": f.get("unit"), "issue": "unknown_unit"})

    flags = []
    seen = set()
    for org in rec.get("organizationFlags") or []:
        o = org.get("organization") or {}
        for fl in org.get("notificationFlags") or []:
            key = (o.get("code"), fl.get("flagType"))
            if key in seen:  # the API repeats flags once per follow-up
                continue
            seen.add(key)
            flags.append({"notification_id": nid, "country_code": o.get("code"),
                          "country_name": o.get("description"), "role": fl.get("flagType")})

    measures = [{
        "notification_id": nid,
        "taken_by_iso": (m.get("takenBy") or {}).get("isoCode"),
        "action": _desc(m.get("actionTaken")),
    } for m in product.get("measures") or []]

    return notif, findings, flags, measures, issues


def run(db_path: Path = DB_PATH, raw_dir: Path = RAW_DIR) -> dict[str, int]:
    buckets = {k: [] for k in ("notifications", "findings", "country_flags", "measures", "parse_issues")}
    for rec in iter_latest_records(raw_dir):
        n, f, c, m, i = flatten(rec)
        buckets["notifications"].append(n)
        buckets["findings"] += f
        buckets["country_flags"] += c
        buckets["measures"] += m
        buckets["parse_issues"] += i

    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute("create schema if not exists raw")
    tmp = Path("data/tmp")
    tmp.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, rows in buckets.items():
        path = tmp / f"{name}.jsonl"
        with path.open("w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        if rows:
            con.execute(f"create or replace table raw.{name} as "
                        f"select * from read_json_auto('{path}', sample_size=-1, "
                        f"dateformat='{_NO_DATES}', timestampformat='{_NO_DATES}')")
        elif name == "parse_issues":  # keep the table so dbt sources always resolve
            con.execute("create or replace table raw.parse_issues (notification_id bigint, "
                        "finding_seq int, field varchar, raw_value varchar, issue varchar)")
        counts[name] = len(rows)
    # reference data: EU food imports by origin (src/rasff/imports.py)
    imports = Path("data/reference/food_imports.csv")
    if imports.exists():
        con.execute(f"create or replace table raw.food_imports as "
                    f"select * from read_csv('{imports}', header=true, "
                    "columns={'partner_iso': 'varchar', 'year': 'integer', "
                    "'tonnes': 'double', 'value_eur': 'double'})")
        counts["food_imports"] = con.execute("select count(*) from raw.food_imports").fetchone()[0]
    else:
        con.execute("create or replace table raw.food_imports "
                    "(partner_iso varchar, year integer, tonnes double, value_eur double)")
        counts["food_imports"] = 0
    con.close()
    log.info("loaded %s", counts)
    return counts


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run())


if __name__ == "__main__":
    main()
