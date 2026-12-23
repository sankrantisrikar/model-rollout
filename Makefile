# make demo     open the rollout page on a free local port
# make test     every test (browser tests are skipped if no browser is installed)
# make lint     check the code and that the docs match the saved results
# make bench    rerun both benchmarks and refresh the tables in the docs
# make models   train the four model versions again
# make mutants  plant bugs one at a time and check that the tests notice
# make record   re-record the screenshot, video and static replay
PY := .venv/bin/python

.PHONY: demo test lint bench models mutants record
demo: .venv/ready
	$(PY) -m rollout.server

test: .venv/dev
	$(PY) -m pytest -q

lint: .venv/dev
	$(PY) -m ruff check .
	$(PY) -m bench.report --check

bench: .venv/ready
	$(PY) -m bench.compare
	$(PY) -m bench.peeking
	$(PY) -m bench.report

models: .venv/ready
	$(PY) -m scripts.train_models

mutants: .venv/dev
	$(PY) -m scripts.mutation_check

record: .venv/dev
	$(PY) -m scripts.record_demo

.venv/ready: requirements.txt
	python3 -m venv .venv
	$(PY) -m pip install -q --disable-pip-version-check -r requirements.txt
	touch $@

.venv/dev: .venv/ready requirements-dev.txt
	$(PY) -m pip install -q --disable-pip-version-check -r requirements-dev.txt
	touch $@
