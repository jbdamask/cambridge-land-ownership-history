# Lot by Lot: Cambridge, 1854 to today

A map of who owned each lot in Cambridge, Massachusetts, era by era, built only from public records: the city atlases, the Middlesex South Registry of Deeds and the City of Cambridge's parcel and assessor data. Each owner comes from a saved copy of one of those records.

## Run it

```
make run
```

This one command sets up the Python environment, builds the map from the saved sources, and opens it in your default browser at http://127.0.0.1:8765/ (or at the next free port when 8765 is taken; the terminal prints the address). Press Ctrl+C in the terminal to stop it.

The map opens on today's owners at city zoom, with the whole city outline in view and the cursor in the search box. From there:
- **Zoom in** to go from hex tiles, each colored by the owner holding most of its ground, to the lot lines themselves.
- **Step through the eras** with the previous and next buttons at the bottom, by clicking an era in the list, or with the left and right arrow keys while the search box is empty. The banner at the top names the era, its kind (atlas, deeds or city data) and its source.
- **Look for the dashed outlines**: each one is a transcribed area, where past owners have been read from the sources, labeled in every era.

## What it needs

- **uv**, which makes the Python environment and installs Python 3.15 and the packages in requirements.txt: https://docs.astral.sh/uv/
- **The source store**: the folder of saved source copies named by `source_store` in `config/paths.json` (by default `~/.cambridge-land-ownership-history/sources/`). The build reads the saved copies from it, and the map opens them from it when you click a source.
- A desktop browser.

The first run also downloads the headless Chromium the browser tests use.

## Other commands

| Command | What it does |
|---|---|
| `make build` | Builds the map's files into `build/` without opening the map |
| `make test` | Runs the tests, browser tests included |
| `make test-land` | Runs the tests the landing gate runs: `make test` without the browser tests unless web code changed, and without the source-store test unless store code changed (`tools/land_gate.py` says how it decides) |
| `make live` | Serves a map that rebuilds itself from its own checkout of main every time new work lands there (checked every 2 minutes); an open page picks up each new build within 30 seconds, keeping its era and view, and names the change for a few seconds. A build that fails leaves the last good one on show |
| `.venv/bin/python -m landmap.serve --open --port 8800` | Serves the map already built, starting from another port |

## Tests on GitHub

GitHub Actions runs the team's tests and the whole project suite on every push to main and on every pull request (`.github/workflows/tests.yml`). It has no secrets and no AWS access, so the tests marked `needs_store`, which read the real source store, are left out there; `make test` runs them on a machine that has the store.

A failed run on main opens a GitHub issue titled "Tests fail on main" with the `bug` label, or adds a comment to that issue while it is open. `infinite-source/tools/issue_check.py` reports `bug` issues, so the lead's next check-in turns it into a bug bead.

Where each data file comes from and what it holds is in docs/DATA.md; the map's own art and name are in docs/ART.md.
