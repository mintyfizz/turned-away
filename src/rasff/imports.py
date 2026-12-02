"""Extract: EU food imports by origin country, from Eurostat Comext (DS-045409).

Border-rejection counts mostly show who the EU buys from. Dividing them by how
much food the EU imports from each country turns them into a rate that can be
compared. Food here means HS chapters 01-24 (animals, plants, fats, prepared
food, beverages, tobacco), extra-EU imports into the EU-27, per year.

Writes data/reference/food_imports.csv: partner_iso, year, tonnes, value_eur.
Cheap (one request per year), so the daily job refreshes it; if Eurostat is
down the previous file is kept.
"""
from __future__ import annotations

import argparse
import csv
import logging
from datetime import date
from pathlib import Path

import requests

log = logging.getLogger("imports")
URL = "https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/DS-045409"
OUT = Path("data/reference/food_imports.csv")
FOOD_CHAPTERS = [f"{c:02d}" for c in range(1, 25)]
INDICATORS = {"QUANTITY_IN_100KG": "tonnes", "VALUE_IN_EUROS": "value_eur"}


def _decode(payload: dict) -> list[dict]:
    """Unpack a JSON-stat response into rows of {partner, indicator, value}."""
    dims, sizes = payload["id"], payload["size"]
    cats = {d: list(payload["dimension"][d]["category"]["index"]) for d in dims}
    # the index can be a list or a {code: position} dict
    for d in dims:
        idx = payload["dimension"][d]["category"]["index"]
        if isinstance(idx, dict):
            cats[d] = sorted(idx, key=idx.get)
    rows = []
    for flat, value in payload.get("value", {}).items():
        flat, coords = int(flat), {}
        for d, n in zip(reversed(dims), reversed(sizes), strict=True):
            coords[d] = cats[d][flat % n]
            flat //= n
        rows.append({"partner": coords["partner"], "indicator": coords["indicators"], "value": value})
    return rows


def fetch_year(year: int, session: requests.Session | None = None) -> dict[str, dict]:
    s = session or requests.Session()
    params = [("format", "JSON"), ("lang", "EN"), ("freq", "A"), ("reporter", "EU"),
              ("flow", "1"), ("time", str(year))]
    params += [("product", c) for c in FOOD_CHAPTERS] + [("indicators", i) for i in INDICATORS]
    r = s.get(URL, params=params, timeout=120)
    r.raise_for_status()
    totals: dict[str, dict] = {}
    for row in _decode(r.json()):
        p = totals.setdefault(row["partner"], {"tonnes": 0.0, "value_eur": 0.0})
        if row["indicator"] == "QUANTITY_IN_100KG":
            p["tonnes"] += row["value"] / 10  # 100 kg -> tonnes
        else:
            p["value_eur"] += row["value"]
    return totals


def run(first_year: int = 2020, out: Path = OUT) -> int:
    rows = []
    for year in range(first_year, date.today().year + 1):
        try:
            totals = fetch_year(year)
        except requests.RequestException as exc:
            log.warning("no Comext data for %s (%s)", year, exc)
            continue
        if not totals:
            log.info("%s not published yet", year)
            continue
        rows += [{"partner_iso": k, "year": year, "tonnes": round(v["tonnes"], 1),
                  "value_eur": round(v["value_eur"])} for k, v in sorted(totals.items())]
        log.info("%s: %s partners", year, len(totals))
    if not rows:
        log.warning("Comext returned nothing; keeping %s as it is", out)
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with tmp.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["partner_iso", "year", "tonnes", "value_eur"])
        w.writeheader()
        w.writerows(rows)
    tmp.replace(out)
    log.info("wrote %s rows to %s", len(rows), out)
    return len(rows)


def main() -> None:
    p = argparse.ArgumentParser(description="Fetch EU food imports by origin from Eurostat Comext")
    p.add_argument("--first-year", type=int, default=2020)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(first_year=args.first_year)


if __name__ == "__main__":
    main()
