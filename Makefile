.PHONY: install test lint ingest imports backfill load transform export docs health dashboard all sample

install:
	python -m pip install -e ".[dev]"

test:
	python -m pytest -q

# new and updated notifications only (daily)
ingest:
	python -m rasff.ingest

# every notification since 2020 (~34k; takes a few hours, safe to resume)
backfill:
	python -m rasff.ingest --full

imports:
	python -m rasff.imports

load:
	python -m rasff.load

transform:
	cd dbt && dbt build --profiles-dir .

export:
	python -m rasff.export

docs:
	cd dbt && dbt docs generate --profiles-dir . --static && mkdir -p ../site/docs && cp target/static_index.html ../site/docs/index.html

health:
	python -m rasff.health

lint:
	ruff check src tests

dashboard: export
	cd site && python -m http.server 8000

all: ingest imports load transform export docs

# run the whole thing offline on the 45 real records in tests/fixtures
sample:
	python -c "from pathlib import Path; from rasff import load; load.run(raw_dir=Path('tests/fixtures'))"
	cd dbt && dbt build --profiles-dir .
