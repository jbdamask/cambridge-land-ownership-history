# One Python environment per tree, in .venv (git-ignored), made with uv.
# The packages and Chromium are installed again only when requirements.txt
# is newer than the stamp file inside .venv.

PY := .venv/bin/python
STAMP := .venv/.requirements.stamp

.PHONY: venv test test-land build run live crops crops-check deed-crops deed-crops-check

venv: $(STAMP)

$(PY):
	uv venv --python "$$(cat .python-version)" .venv

$(STAMP): requirements.txt | $(PY)
	uv pip sync --python $(PY) requirements.txt
	$(PY) -m playwright install chromium
	touch $(STAMP)

# Only tests/: land.py runs infinite-source/tests itself.
# In parallel (pytest-xdist, one worker per core). Session fixtures run once per worker, each in
# its own temp folder; the browser tests' server takes a free port, so workers never share one.
test: venv
	$(PY) -m pytest -q -n auto tests

# The landing gate (fast_tests in infinite-source/project.json, run by land.py on the merge): make test, less
# tests/browser unless web code changed and less needs_store tests unless the store code or manifest changed,
# judged by the diff against origin/main (tools/land_gate.py). `$(PY) tools/land_gate.py --dry-run` shows the choice.
test-land: venv
	$(PY) tools/land_gate.py

build: venv
	$(PY) -m landmap.build

run: build
	$(PY) -m landmap.serve --open

# A map that rebuilds itself as work lands on main, from its own checkout under
# ~/.cambridge-land-ownership-history/live/ (landmap/live.py); the open page picks up each new build.
live: venv
	$(PY) -m landmap.live --open

# Name crops in data/transcription/<era>/crops/ are cut from the saved scans in the source store
# (infinite-source/GENERATED.json). crops-check exits 1 when one differs from a fresh cut, and
# skips when the store is absent.
crops: venv
	$(PY) -m landmap.trace crops

crops-check: venv
	$(PY) -m landmap.trace crops --check

# Deed crops in data/deeds/crops/ are cut from the saved registry page images (infinite-source/GENERATED.json).
# deed-crops-check exits 1 when one differs from a fresh cut, and skips when the store is absent.
deed-crops: venv
	$(PY) -m landmap.deeds crops

deed-crops-check: venv
	$(PY) -m landmap.deeds crops --check
