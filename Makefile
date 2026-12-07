# One Python environment per tree, in .venv (git-ignored), made with uv.
# The packages and Chromium are installed again only when requirements.txt
# is newer than the stamp file inside .venv.

PY := .venv/bin/python
STAMP := .venv/.requirements.stamp

.PHONY: venv test build run

venv: $(STAMP)

$(PY):
	uv venv --python "$$(cat .python-version)" .venv

$(STAMP): requirements.txt | $(PY)
	uv pip sync --python $(PY) requirements.txt
	$(PY) -m playwright install chromium
	touch $(STAMP)

# Only tests/: land.py runs infinite-source/tests itself.
test: venv
	$(PY) -m pytest -q tests

build: venv
	$(PY) -m landmap.build

run: build
	$(PY) -m landmap.serve --open
