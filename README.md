# Turned away

**What food the EU refuses at its borders, from where, and why.**

[![daily-refresh](https://github.com/mintyfizz/turned-away/actions/workflows/daily.yml/badge.svg)](https://github.com/mintyfizz/turned-away/actions/workflows/daily.yml)
[![ci](https://github.com/mintyfizz/turned-away/actions/workflows/ci.yml/badge.svg)](https://github.com/mintyfizz/turned-away/actions/workflows/ci.yml)
[![deploy-site](https://github.com/mintyfizz/turned-away/actions/workflows/site.yml/badge.svg)](https://github.com/mintyfizz/turned-away/actions/workflows/site.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![dbt](https://img.shields.io/badge/dbt-duckdb-FF694B)
![DuckDB](https://img.shields.io/badge/warehouse-DuckDB-FFF000)

### ▶ [Live dashboard: mintyfizz.github.io/turned-away](https://mintyfizz.github.io/turned-away/) · [Data model docs](https://mintyfizz.github.io/turned-away/docs/)

Rebuilt every morning from the European Commission's Rapid Alert System for Food and Feed (RASFF),
joined with EU food import volumes from Eurostat Comext.

[![Turned away dashboard: hero figures and world map of border rejections](docs/img/dashboard-hero-map.png)](https://mintyfizz.github.io/turned-away/)

---

## Why this exists

When an EU border post stops a food shipment, or a national authority finds a dangerous product on
the market, it files a notification in RASFF. There are about 34,000 since 2020, and about a
quarter of them are **border rejections**. The data is public, but nobody can use it as it comes:

- **Lab results are free text** written by 27+ national authorities in their own languages and number
  formats: `0,15`, `17.6+/-5.3`, `0,6; 0,363; 0,5`, `<0.01`, `nicht nachweisbar`, `Wykryto`.
- **Units are inconsistent** (`µg/kg - ppb`, `mg/kg - ppm`, a limit of `8 µg` with the unit `/kg` in a
  separate field) and sometimes plain wrong.
- **A notification has several origins, several actions and several findings**, so naive counts
  double-count.
- **The API is a web-app backend**, not a documented data feed: paginated, slow, and some records
  return a permanent server error.

This project turns that into a tested, incrementally refreshed warehouse and a public dashboard that
answers three questions: **where does refused food come from, what was wrong with it, and what
happened to it?** And, because raw counts mostly show who the EU buys from, a fourth: **which
origins are risky relative to how much food the EU imports from them?**

## The dashboard

| | |
|---|---|
| ![Story cards and outcome bar](docs/img/dashboard-stories-outcomes.png) | **Stories in the data** are recomputed for every filter: the case that keeps repeating, the most extreme lab result, the origin rising fastest, and how much never reaches a shop. **What happens to it** folds ~40 RASFF action types into outcomes a reader understands: destroyed, sent back, detained, pulled from shops. |
| ![Severity strip plot](docs/img/dashboard-severity.png) | **How far over the limit**: every notification with a measured value, as a multiple of its legal maximum on a log scale, by hazard. Mycotoxins cluster at 1-10×; pesticide residues spread to several hundred times the limit. |
| ![Rejection rates relative to trade](docs/img/dashboard-rates.png) | **Relative to trade**: notifications per 100,000 tonnes of food the EU imports from each origin. Türkiye has the most border rejections but ranks around #9 per tonne; Sudan, Iran and Georgia lead. The scatter shows volume against risk, and the map can be shaded by this rate instead of raw counts. |
| ![Product × hazard matrix and border posts](docs/img/dashboard-matrix-posts.png) | **Product × hazard** and **border posts** (the EU country that raised the alert). Every bar, cell and country on the map is a filter, so the whole page can be narrowed to, say, *aflatoxins in nuts from Africa stopped by the Netherlands*. |
| ![Calendar heatmap](docs/img/dashboard-calendar.png) | **One square per day** over the last year. Every chart has a table or tooltip behind it, and the page follows the reader's light or dark mode. |
| ![Pipeline health](docs/img/dashboard-health.png) | **Pipeline health**, on the page itself: data freshness, what the last run fetched or skipped, dbt tests passed, the parse rate per month against its 85% floor, and every change RASFF made to a notification after publishing it (from a dbt snapshot). |

**Every view is a link.** Filters live in the URL, so
[`#iso=NG&hazard=pathogenic micro-organisms`](https://mintyfizz.github.io/turned-away/#iso=NG&hazard=pathogenic+micro-organisms)
opens straight onto Nigerian rejections for microbiological hazards.

The dashboard is one static `index.html` and one `data.json` (dictionary-encoded, a few MB for the full
history), so it costs nothing to host, loads in about a second, and does all filtering in the browser.

---

## Architecture

```mermaid
flowchart TB
    subgraph SRC["Sources"]
        API["RASFF Window<br/>public backend API"]
        CX["Eurostat Comext<br/>EU food imports by origin"]
    end

    subgraph EXTRACT["Extract · src/rasff/ingest.py"]
        ING["Incremental crawler<br/>1 worker · backoff · PII stripped"]
        STATE[("data/state/seen.json<br/>id → last validation date")]
        RUNS[("data/state/runs.jsonl<br/>one line per run")]
        IMP["imports.py<br/>HS 01-24 · per year"]
    end

    subgraph LAKE["Raw zone (append-only)"]
        RAW[("data/raw/*.jsonl.gz<br/>one file per run, as received")]
    end

    subgraph LOAD["Load · src/rasff/load.py"]
        PARSE["Flatten + parse<br/>lab values & units → mg/kg"]
    end

    subgraph WH["DuckDB warehouse"]
        RAWS[("raw.*<br/>notifications · findings<br/>country_flags · measures<br/>parse_issues")]
        STG["staging.* (views)"]
        MARTS["marts.* (tables)"]
        SNAP[("snapshots.*<br/>type 2 history")]
    end

    subgraph SERVE["Serve"]
        EXP["export.py<br/>data.json"]
        SITE["site/index.html<br/>d3 · static"]
        PAGES(["GitHub Pages"])
        CSV(["CSV marts<br/>workflow artifact"])
        DOCS(["dbt docs at /docs"])
        HEALTH{"health check"}
        ISSUE(["GitHub issue<br/>on failure"])
    end

    API -->|search pages + detail per id| ING
    ING <--> STATE
    ING --> RUNS --> EXP
    CX --> IMP --> RAWS
    ING --> RAW --> PARSE --> RAWS
    RAWS -->|dbt build: models + tests| STG --> MARTS
    MARTS --> EXP --> SITE --> PAGES
    MARTS --> CSV
    MARTS <--> SNAP
    MARTS --> DOCS --> PAGES
    MARTS --> HEALTH -->|stale or failed| ISSUE
```

**Design choices**

| Decision | Why |
|---|---|
| **Raw JSON is the source of truth.** Every run appends a new gzipped JSONL file; nothing is edited. | Parsers improve over time. Rebuilding the warehouse from raw files means a parser fix applies to the full history with no re-download. |
| **The warehouse is rebuilt on every run** (`load` recreates `raw.*`, dbt rebuilds the rest). | At ~35k notifications a full rebuild takes seconds in DuckDB, which is simpler and safer than incremental merges. Latest version of each notification wins. |
| **Incremental extraction**, not incremental transformation. | The expensive part is the API (≈1 request per notification). A state file maps each id to its validation date, so a notification is fetched again only when RASFF changes it. |
| **Dates stay text until dbt.** | RASFF writes `dd-mm-yyyy`. Letting DuckDB auto-detect would read `03-11` as March 11. dbt parses with an explicit format, and a `not_null` test catches a format change. |
| **DuckDB + dbt, no server.** | The whole warehouse is one file. CI, a laptop and the dashboard build all run the same code with no infrastructure. |
| **Static dashboard.** | No backend to secure or pay for; the daily job publishes a new snapshot. |
| **Rates use trade volume, not population or value.** | Tonnes imported is the closest available measure of how many consignments could have been checked. Comext is country × HS chapter × year, so rates are per origin, not per product. |
| **History through a dbt snapshot.** | The warehouse is rebuilt from the latest version of every notification, so edits RASFF makes later would be lost. The snapshot keeps every version, and the warehouse file is cached between runs so the history accumulates. |

## Data model

```mermaid
flowchart LR
    classDef src fill:#e8f1fc,stroke:#257de0,color:#0e3d7e
    classDef stg fill:#f3f3f3,stroke:#8a8a8a,color:#191919
    classDef mart fill:#fde9df,stroke:#f47230,color:#7a2e08
    classDef seed fill:#e3f7f2,stroke:#00b894,color:#00513f
    classDef snap fill:#efeafd,stroke:#6a4ce2,color:#2d1a7a

    n[raw.notifications]:::src --> sn[stg_notifications]:::stg
    f[raw.findings]:::src --> sf[stg_findings]:::stg
    c[raw.country_flags]:::src --> sc[stg_country_flags]:::stg
    m[raw.measures]:::src --> sm[stg_measures]:::stg
    p[raw.parse_issues]:::src
    fi[raw.food_imports]:::src --> sfi[stg_food_imports]:::stg

    sf --> ff[fct_findings]:::mart
    sn --> ff
    sn --> fo[fct_notification_origins]:::mart
    sc --> fo
    ff --> fo
    af[seed: african_countries]:::seed --> fo
    sn --> fnot[fct_notifications]:::mart
    sm --> fnot
    sc --> fnot
    fo --> ma[mart_africa_border_rejections]:::mart
    sf --> mq[mart_parse_quality]:::mart
    fo --> mr[mart_origin_rates]:::mart
    sfi --> mr
    fnot --> snap[(snap_notification_status)]:::snap
    snap --> msc[mart_status_changes]:::mart
    iso[seed: iso_countries]:::seed -.->|map codes| exp((export.py))
    fo --> exp
    fnot --> exp
```

```mermaid
erDiagram
    fct_notifications ||--o{ fct_notification_origins : "has origins"
    fct_notifications ||--o{ fct_findings : "has findings"
    fct_notification_origins }o--|| african_countries : "origin_iso = iso2"

    fct_notifications {
        bigint notification_id PK
        date validated_date
        varchar classification
        boolean is_border_rejection
        varchar risk_decision
        varchar notifying_country "EU country that raised it"
        varchar fate "destroyed, sent back, detained..."
    }
    fct_notification_origins {
        bigint notification_id FK
        varchar origin_iso "grain: notification x origin"
        varchar product_category
        varchar main_hazard_type
        varchar main_substance
        double max_times_over_limit
    }
    fct_findings {
        varchar finding_id PK
        bigint notification_id FK
        varchar substance
        double result_mg_per_kg
        double limit_mg_per_kg
        double times_over_limit
        boolean is_ratio_suspect
    }
```

| Model | Grain | What it is for |
|---|---|---|
| `stg_notifications` | notification | Typed and cleaned header: parsed dates, lower-cased categories, `is_border_rejection`. |
| `stg_findings` | lab finding | Parsed result and legal limit, both converted to **mg/kg** where the unit allows it. |
| `stg_country_flags` | notification × country × role | Origin, notifying, distribution, operator, flagged-for-attention. Drops INFOSAN pseudo-country. |
| `stg_measures` | action taken | Folds ~40 RASFF actions into eight `fate` values. |
| `fct_findings` | lab finding | Result ÷ limit as `times_over_limit`, with `is_ratio_suspect` for ratios above 1,000×. |
| `fct_notification_origins` | notification × origin | The table to **count by country**. A product "from the USA via the Netherlands" has two rows; the worst non-suspect finding sets the main hazard. |
| `fct_notifications` | notification | One `fate` per notification (most final action wins), risk decision and the notifying country. |
| `mart_africa_border_rejections` | country × category × hazard | Border rejections of African origin, the project's original question. |
| `mart_parse_quality` | result status × unit family | How much of the raw lab text became usable numbers. |
| `stg_food_imports` | origin × year | Extra-EU food imports into the EU-27 (HS 01-24) from Eurostat Comext, in tonnes and euros. Aggregates and EU members removed. |
| `mart_origin_rates` | origin × year | Border rejections per 100,000 tonnes and per €1 bn of food imports. The running year is compared with the latest published trade year. |
| `snap_notification_status` | notification × version | dbt snapshot (check strategy) of classification, risk decision, fate and distribution status. |
| `mart_status_changes` | change | One row per field RASFF changed after a notification was first loaded: old value, new value, when. |

## Parsing the mess

Every row below is a real string from RASFF, and each one has a unit test (`tests/test_parse.py`).

| RASFF sends | Meaning | Parsed as |
|---|---|---|
| `0,15` | decimal comma | 0.15 |
| `17.6+/-5.3` | value with measurement uncertainty | 17.6, uncertainty 5.3 |
| `0,6; 0,363; 0,5` | three samples in one field | max 0.6, 3 samples |
| `1)1.5E+03cfu/g , 2)3.7E+02cfu/g …` | numbered samples, scientific notation | max 8,100 |
| `> 24 ± 20.4 %` | lower bound | ≥ 24 |
| `Wykryto`, `positiv`, `nachweisbar` | "detected" (Polish, German) | detected |
| `nie wykryto`, `Abscence`, `no detected` | "not detected", typos included | absent |
| limit `8 µg` + unit `/kg` | unit split across two fields | 8 µg/kg |
| `µg/kg - ppb` vs `mg/kg - ppm` | different scales | everything to mg/kg |
| `1,100` | 1.1 or 1,100? | read as 1.1, **flagged** `ambiguous_separator` |
| `/`, `mg/kg` (value field) | no value at all | `unparsed`, never guessed |

Anything the parser does not understand goes to `raw.parse_issues` with the raw text, so the issues
log drives the next parser improvement. On real data about 89% of lab results that carry a value
become usable numbers or detected/absent flags.

## Data quality and reliability

**Tests:** 51 Python unit tests (parsers, incremental ingest, failure handling, run logging) and 27
dbt data tests run on every build, and again in CI on every push and pull request against real
fixture records. A failing test stops the deploy, so the dashboard never shows a broken build.

| Check | Catches |
|---|---|
| `unique` / `not_null` on every key | duplicate or missing notifications after a re-fetch |
| `not_null` on `validated_at` | RASFF changing its date format |
| `accepted_values` on classification, role, result status, fate | new categories appearing upstream |
| `relationships` origins → notifications | orphaned bridge rows |
| `unique_combination` (notification, origin) | double counting by country |
| non-negative `times_over_limit` | unit conversion bugs |
| **`parse_rate_floor`** | fails the build if usable lab results drop below 85%, i.e. labs started writing results in a new way |

**Failure handling**

- **Retries with backoff** on 429/5xx, with one worker and a delay between requests to stay polite to
  a public service.
- **Broken records don't stop the run.** A few notifications return a permanent HTTP 500. They are
  skipped, logged and left out of the state file, so the next run tries again. More than 50 failures
  in one run aborts, because that means the API is down, not one bad record.
- **Crash-safe state.** Records are flushed to disk before the state file says they exist, and the
  state is written atomically (temp file + rename).
- **Killed runs lose nothing.** If a run is cancelled mid-write, the loader keeps every record before
  the cut-off point of the truncated gzip.
- **Suspect values are flagged, not deleted.** Limits are typed by hand and sometimes carry the wrong
  unit (a 0.01 mg/kg limit entered as 0.01 µg/kg gives "36,000× the limit"). Ratios above 1,000× stay
  in `fct_findings` with `is_ratio_suspect = true` and are left out of severity figures.

**Observability.**

- Every ingest run appends what it did to `data/state/runs.jsonl`: records fetched, records skipped,
  and whether it caught up, stopped at its budget, or failed.
- `python -m rasff.health` fails the job when the newest notification is more than four days old
  (RASFF does not publish at weekends) or the last run ended in an error. A failure opens a GitHub
  issue labelled `pipeline-failure`, or comments on the open one, so an alert never goes unnoticed.
- The dashboard shows the same signals in its **Pipeline health** section, and the parse rate per
  month makes a slow parser regression visible before it hits the 85% floor.

**Privacy.** RASFF records include the name and e-mail of a contact at the notifying authority.
`ingest.py` drops that field before anything is written to disk.

## Orchestration

```mermaid
flowchart TB
    cron(["05:17 UTC daily<br/>or manual run"]) --> T["pytest"]
    T --> R["restore data/ from cache"]
    R --> I["ingest --full --max-new 12000"]
    I --> S["save data/ to cache<br/>(always, even on failure)"]
    S --> CX["fetch Comext imports<br/>(keeps last file if down)"]
    CX --> L["load → dbt build<br/>(models, snapshot, tests)"]
    L --> S2["save data/ incl. warehouse"]
    L --> E["export CSV marts<br/>(workflow artifact)"]
    L --> X["export data.json + dbt docs"]
    X --> P["deploy to GitHub Pages"]
    P --> HC{"health check"}
    HC -->|stale or failed| IS["open / update<br/>GitHub issue"]

    pr(["any push or pull request"]) --> CI["ruff · pytest · dbt build<br/>on fixtures (ci.yml)"]

    push(["push to site/, dbt/,<br/>load, parse or export"]) --> R2["restore cached data/"]
    R2 --> L2["load → dbt build → export"]
    L2 --> P
```

- **`daily-refresh`** walks every search page (cheap) but fetches details only for new or changed
  notifications. Each run stops fetching after 210 minutes or 12,000 records, so it always leaves
  time to build and deploy; the first backfill spreads over a few runs, after which a run fetches a
  few dozen records.
- **`ci`** runs on every push and pull request: ruff, pytest, and a full `dbt build` (models, snapshot,
  tests) on the fixture records, with no network access needed.
- **`deploy-site`** republishes the dashboard from cached data in about a minute when the page or the
  data model changes, without calling the API.
- Only `daily-refresh` writes the cache, and its concurrency group stops two runs from overlapping.

## Repository layout

```
.github/workflows/
  daily.yml            scheduled extract → load → dbt → deploy → health check
  site.yml             fast redeploy of the dashboard from cached data
  ci.yml               lint, tests and dbt build on every push / PR
src/rasff/
  client.py            RASFF Window API client (retries, backoff, politeness)
  ingest.py            incremental extraction to append-only raw files, run log
  imports.py           EU food imports by origin from Eurostat Comext
  parse.py             lab value and unit parsers
  load.py              raw JSONL → DuckDB raw.* tables
  export.py            marts → site/data.json
  health.py            freshness and last-run check (non-zero exit = alert)
dbt/
  models/staging/      typed, cleaned views (one per raw table)
  models/marts/        facts and marts
  snapshots/           type 2 history of notification status
  seeds/               African countries, ISO numeric codes for the map
  tests/               parse-rate floor and generic tests
site/index.html        the dashboard (vanilla JS + d3, no build step)
tests/                 pytest: parsers, ingest, load
```

## Run it locally

```bash
make install       # Python deps, dbt-duckdb
make sample        # offline: 45 real border rejections in tests/fixtures → dbt build
make backfill      # first full pull (~34k notifications, a few hours, safe to stop and resume)
make all           # daily: new notifications → imports → load → dbt build → dashboard data → docs
make health        # fails if the data is stale or the last run errored
make lint          # ruff
make dashboard     # serve the dashboard at http://localhost:8000
make test
```

Query the warehouse directly:

```bash
duckdb data/warehouse.duckdb \
  "select origin_country, count(distinct notification_id) as rejections
   from marts.fct_notification_origins
   where is_border_rejection group by 1 order by 2 desc limit 10"
```

## Limitations

- **A notification is not a verdict.** It reports a risk found by an authority; it is not proof that a
  product harmed anyone.
- **Countries that test more report more.** Counts reflect control effort as much as risk.
- **"Stopped by" is the notifying country,** which for border rejections is the border post; for market
  alerts it is where the problem was found.
- **History starts with the backfill.** RASFF Window's public search covers recent years; older
  notifications are not in scope.
- **Rates are per origin, not per product.** Comext is used at HS-chapter level and summed over food
  chapters 01-24; a country exporting mostly bulk grain will look safer per tonne than one exporting
  spices. Imports are EU-27 totals, while a rejection is raised by one border post.
- **`times_over_limit` compares the worst sample with the legal maximum.** Values below 1× happen when
  a limit applies to a sum of substances or a different basis.

## Roadmap

- Product-level rates: map RASFF product categories to HS chapters for rejections per tonne by product.
- A Databricks version of the pipeline (Delta tables, Delta Live Tables expectations instead of dbt tests).
- Repeat-offender detection: the same product × origin × hazard within N days.
- Parquet snapshots of the marts published with each release.

## Source

[RASFF Window](https://webgate.ec.europa.eu/rasff-window/screen/search), European Commission.
Trade: [Eurostat Comext](https://ec.europa.eu/eurostat/comext/newxtweb/) dataset DS-045409, EU trade since 1988 by HS2-4-6 and CN8.
World map: [Natural Earth](https://www.naturalearthdata.com/) via
[world-atlas](https://github.com/topojson/world-atlas).
