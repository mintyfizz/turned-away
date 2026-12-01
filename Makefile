.PHONY: install test ingest backfill load transform export dashboard all sample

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

load:
	python -m rasff.load

transform:
	cd dbt && dbt build --profiles-dir .

export:
	python -m rasff.export

dashboard: export
	cd site && python -m http.server 8000

all: ingest load transform export

# run the whole thing offline on the 45 real records in tests/fixtures
sample:
	python -c "from pathlib import Path; from rasff import load; load.run(raw_dir=Path('tests/fixtures'))"
	cd dbt && dbt build --profiles-dir .
