"""Serve the map: the page in web/, the built files in build/ and the saved copies in the source store.

  .venv/bin/python -m landmap.serve [--port N] [--open] [--build DIR] [--store DIR] [--data DIR] [--web DIR]

URL paths:
  /           web/ (index.html, js/, theme.css, art/, fonts/, vendor/)
  /build/     the built files (docs/DATA.md "Built files"), default build/
  /store/     the source store (config/paths.json), so a source opens its saved copy. Only a store_path
              that a manifest row (under --data) or the cache's ledger lists is served, through
              Store.path: from the local cache, else restored from the bucket into the cache
  /data/      the committed data, default data/, so a built source's crop (a repo path such as
              data/transcription/<era>/crops/<file>.png) is served at "/" + that path

It listens on 127.0.0.1 only, on --port (default 8765); when that port is taken it takes the next free
one of the 20 after it, else any free port. --port 0 takes a free port. Each folder is resolved again on every
request, so a folder that is a link is followed to where it points now: make live (landmap/live.py) swaps
the build that way. The first line printed on stdout
is "Serving <url>", which tests read to find the port. --open opens that URL in the default browser.
Standard library only, but for restoring an evicted copy from the bucket (landmap.store).
"""
from __future__ import annotations

import argparse
import errno
import functools
import http.server
import os
import posixpath
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

from landmap import paths
from landmap.store import Store

WEB_DIR = paths.ROOT / "web"
_RESTORE = threading.Lock()
# a path that never exists (nothing is under /dev/null), so the handler answers 404; a NUL byte in it
# would make open() raise ValueError and drop the connection instead
MISSING = os.path.join(os.devnull, "missing")
TYPES = {
    ".mjs": "text/javascript",
    ".js": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".geojson": "application/geo+json",
    ".jsonl": "application/jsonl",
    ".svg": "image/svg+xml",
    ".ttf": "font/ttf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".jp2": "image/jp2",
    ".html": "text/html",
    ".csv": "text/csv",
    ".txt": "text/plain",
}


class Handler(http.server.SimpleHTTPRequestHandler):
    """Maps /build/ and /store/ to their folders and everything else to web/."""

    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, **TYPES}

    def __init__(self, *args, roots: dict[str, Path], quiet: bool = True, **kwargs):
        self.roots = roots
        self.quiet = quiet
        super().__init__(*args, directory=str(roots[""]), **kwargs)

    def translate_path(self, path: str) -> str:
        path = urllib.parse.unquote(urllib.parse.urlsplit(path).path)
        clean = posixpath.normpath(path)
        if clean in (".", ""):
            clean = "/"
        parts = [p for p in clean.split("/") if p and p not in (".", "..")]
        root, name = self.roots[""], ""
        if parts and parts[0] in self.roots and parts[0] != "":
            name = parts[0]
            root, parts = self.roots[name], parts[1:]
        # resolved on each request, so a root that is a link (make live swaps one) is followed to the
        # folder it names now, and the whole file comes from that one folder
        root = root.resolve()
        if name == "store":
            target = self._saved_copy(root, "/".join(parts))
            if target is None:
                return MISSING
        else:
            target = root.joinpath(*parts) if parts else root
        # a path that leaves its root (a link, say) is served as missing
        try:
            target.resolve().relative_to(root)
        except ValueError:
            return MISSING
        out = str(target)
        if path.endswith("/") and not out.endswith("/"):
            out += "/"
        return out

    def _saved_copy(self, root: Path, store_path: str) -> Path | None:
        """The saved copy a manifest or ledger row lists at store_path, through Store.path: from the
        cache, else restored from the bucket into the cache (never a request to the original site).
        None when no row lists it or the bucket cannot give it back."""
        store = Store(root=root, data_dir=self.roots["data"])
        row = next((r for r in store.all_rows() if r.get("store_path") == store_path), None)
        if row is None:
            return None
        try:
            if (root / store_path).is_file():
                return store.path(row)
            with _RESTORE:  # one download at a time: Store.path names its temp file by process
                return store.path(row)
        except Exception as err:  # no AWS access, or the bucket lacks it: served as missing
            print(f"could not restore {store_path} from the bucket: {err}", file=sys.stderr, flush=True)
            return None

    def end_headers(self) -> None:
        # the page and the build change between runs; never serve a stale copy
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def list_directory(self, path):  # no folder listings
        self.send_error(404, "Not found")
        return None

    def log_message(self, format: str, *args) -> None:
        if not self.quiet:
            super().log_message(format, *args)


def make_server(port: int, web: Path, build: Path, store: Path, quiet: bool = True,
                data: Path | None = None) -> http.server.ThreadingHTTPServer:
    # absolute but not resolved: Handler resolves each root per request, so a swapped link is followed
    roots = {"": Path(os.path.abspath(web)), "build": Path(os.path.abspath(build)),
             "store": Path(os.path.abspath(store.expanduser())),
             "data": Path(os.path.abspath(data or paths.DATA_DIR))}
    handler = functools.partial(Handler, roots=roots, quiet=quiet)
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)


def bind(port: int, web: Path, build: Path, store: Path, quiet: bool = True,
         data: Path | None = None) -> http.server.ThreadingHTTPServer:
    """make_server on the port asked for, else the next free one of the 20 after it, else any free port.
    Says so on stderr when it takes another port."""
    server = None
    for p in ([port] if port == 0 else [*range(port, port + 21), 0]):
        try:
            server = make_server(p, web, build, store, quiet=quiet, data=data)
            break
        except OSError as err:
            if err.errno != errno.EADDRINUSE:
                raise
    if p != port:
        print(f"Port {port} is taken; using port {server.server_address[1]}.", file=sys.stderr, flush=True)
    return server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m landmap.serve", description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8765, help="port to listen on; 0 takes a free one (default 8765)")
    ap.add_argument("--open", action="store_true", help="open the map in the default browser")
    ap.add_argument("--web", type=Path, default=WEB_DIR)
    ap.add_argument("--build", type=Path, default=paths.BUILD_DIR)
    ap.add_argument("--store", type=Path, default=None, help="source store (default: config/paths.json)")
    ap.add_argument("--data", type=Path, default=paths.DATA_DIR, help="committed data, for crops (default data/)")
    ap.add_argument("--verbose", action="store_true", help="log every request")
    args = ap.parse_args(argv)
    store = args.store or paths.source_store()
    server = bind(args.port, args.web, args.build, store, quiet=not args.verbose, data=args.data)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Serving {url}", flush=True)
    if not (args.build / "eras.json").is_file():
        print(f"No built files in {args.build}: run make build first.", flush=True)
    if not store.expanduser().is_dir():
        print(f"No source store at {store}: sources will not open their saved copies.", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
