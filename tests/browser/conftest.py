"""Browser tests on the fixture: build tests/fixtures/data with tests/fixtures/store into a temp folder,
serve it with landmap.serve on a free port, and give each test a fresh headless Chromium page.

Fixtures:
  built    Path of the fixture build (session)
  server   the base URL, such as http://127.0.0.1:54321/ (session)
  page     a Playwright page at 1280 by 800, not yet opened on the map (one per test)
  app      `page` opened on the map and ready: window.lotByLot is set and the first era is drawn
Helpers for the tests: settle(page) waits until the map is idle; show_era(page, era) shows an era and
waits until it is drawn.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from landmap import paths
from landmap.build import __main__ as build_main

FIX = Path(__file__).resolve().parents[1] / "fixtures"
STORE = FIX / "store"


@pytest.fixture(scope="session")
def built(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("build")
    build_main.run(FIX / "data", STORE, out, log=lambda *_: None)
    return out


@pytest.fixture(scope="session")
def server(built):
    proc = subprocess.Popen(
        [sys.executable, "-m", "landmap.serve", "--port", "0", "--build", str(built), "--store", str(STORE),
         "--data", str(FIX / "data")],
        cwd=paths.ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    first = proc.stdout.readline().strip()
    if not first.startswith("Serving "):
        proc.kill()
        raise RuntimeError(f"landmap.serve did not start: {first!r} {proc.stderr.read()}")
    try:
        yield first.split()[-1]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        try:
            yield b
        finally:
            b.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    p = context.new_page()
    p.errors = []
    p.on("pageerror", lambda e: p.errors.append(str(e)))
    try:
        yield p
    finally:
        context.close()


@pytest.fixture
def app(page, server):
    page.goto(server)
    page.wait_for_function("document.body.dataset.ready === 'true' || document.body.dataset.error", timeout=60000)
    assert page.evaluate("document.body.dataset.error || ''") == ""
    settle(page)
    return page


def settle(page) -> None:
    page.evaluate("window.lotByLot.map.settled()")


def show_era(page, era: str) -> None:
    page.evaluate("(era) => window.lotByLot.map.setEra(era)", era)
    page.wait_for_function("(era) => document.body.dataset.eraShown === era", arg=era)
    settle(page)
