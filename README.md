# Turned away

*What food the EU refuses at its borders, from where, and why.*

**Live dashboard: [mintyfizz.github.io/turned-away](https://mintyfizz.github.io/turned-away/)**, rebuilt every morning.

The EU publishes every food-safety notification it raises through the Rapid Alert
System for Food and Feed (RASFF), roughly 34,000 since 2020 and 10,000 of them
border rejections. The data is public, but it is not clean. Lab results are free
text written by 27 national authorities in their own languages and number formats.
This project turns them into numbers you can compare.

## The mess, with real examples

| What RASFF sends | What it means | Handled as |
|---|---|---|
| `0,15` | 0.15 (decimal comma) | 0.15 |
| `17.6+/-5.3` | value with measurement uncertainty | 17.6, uncertainty 5.3 |
| `0,6; 0,363; 0,5` | three samples in one field | max 0.6, 3 samples |
| `1)1.5E+03cfu/g , 2)3.7E+02cfu/g …` | numbered samples, scientific notation | max 8,100 |
| `> 24 ± 20.4 %` | lower bound | ≥ 24 |
| `Wykryto`, `positiv`, `nachweisbar` | "detected" in Polish and German | detected |
| `nie wykryto`, `Abscence`, `no detected` | "not detected", typos included | absent |
| limit `8 µg` + unit `/kg` | unit split across two fields | 8 µg/kg |
| `µg/kg - ppb` vs `mg/kg - ppm` | different scales | everything to mg/kg |
| `1,100` | 1.1 or 1,100? | read as 1.1, **flagged** |

Nothing gets guessed. Values the parser doesn't understand go into
`raw.parse_issues`, and a dbt test fails the build if the usable share drops
below 85%. On the first real sample, writing parsers for the issues log cut
unparsed values from 20 to 1. The one left ("Cassia senna") is a plant name,
not a number.

## Pipeline

```
RASFF Window public API
   │  src/rasff/ingest.py   incremental, polite (1 worker, retries), contact names stripped
   ▼
data/raw/*.jsonl.gz         append-only, exactly as received
   │  src/rasff/load.py     flatten + parse lab results and units
   ▼
DuckDB  raw.*               notifications · findings · country_flags · measures · parse_issues
   │  dbt                   staging → marts, tests on keys, roles, parse rate, limits
   ▼
marts.mart_africa_border_rejections · fct_notification_origins · fct_findings
   │  src/rasff/export.py   one compact JSON for the browser
   ▼
site/                       static dashboard on GitHub Pages
```

- **Times over the legal limit:** each finding's level and its legal maximum are
  both converted to mg/kg, so `73 µg/kg` against a `2 µg/kg` limit gives 36.5×.
- **Several origins per notification** ("peanuts from the USA, via the
  Netherlands") are kept in a bridge table, so country counts don't double-count.
- **Dates** stay as text until dbt parses them day-first, so DuckDB can't misread
  `03-11` as March 11.
- **Suspect ratios:** limits are typed by hand and sometimes carry the wrong
  unit (a 0.01 mg/kg limit entered as 0.01 µg/kg). Ratios above 1,000× are
  kept but flagged (`is_ratio_suspect`) and left out of severity figures.
- **Broken records:** RASFF returns a permanent server error for a few
  notifications. Ingestion skips them, logs them and retries them next run
  instead of stopping, and aborts only if more than 50 fail (the API is down).
- **Privacy:** RASFF records carry the name and e-mail of a contact at the
  notifying authority. Ingestion drops those fields before anything is written.

## Run it

```bash
make install
make sample      # offline: 45 real border rejections in tests/fixtures
make backfill    # first full pull (~34k notifications, a few hours, resumable)
make all         # daily: new notifications → load → dbt build → dashboard data
make dashboard   # serve the dashboard at http://localhost:8000
make test
```

A GitHub Actions workflow (`.github/workflows/daily.yml`) refreshes the data
every morning, publishes the marts as CSV and deploys the dashboard to GitHub Pages.

## Source

[RASFF Window](https://webgate.ec.europa.eu/rasff-window/screen/search),
European Commission. RASFF notifications report risks detected by authorities.
A notification is not proof that a product was unsafe for consumers, and
countries that test more report more.
