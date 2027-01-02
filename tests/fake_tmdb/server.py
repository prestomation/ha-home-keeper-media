"""A server with the paths of TMDB that Home Keeper Media reads.

The Docker tests run it next to Home Assistant, which gets its address in the variable
``HOME_KEEPER_MEDIA_TMDB_URL``. The component tests use :func:`reply` with no server.
``catalog.json`` has the records in the form of the replies of TMDB. All of them, and
their posters, are invented.

* Each path below ``/3/`` needs the token :data:`TOKEN`. Another token gets 401.
* ``/t/p/<size>/fixture<id>.jpg`` gives a poster, with no token.
"""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
PORT = 8080
#: This is not a real token.
TOKEN = "fixture-read-access-token-00000000000000000000"
CATALOG = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
POSTERS = {path.name: path.read_bytes() for path in (ROOT / "posters").glob("*.jpg")}


def search(kind: str, title: str, year: str) -> dict[str, object]:
    """The records of *kind* whose title has each word of *title*."""
    words = title.casefold().split()
    found = [
        record
        for key, record in CATALOG.items()
        if key.startswith(f"{kind}/")
        and str(record.get("release_date") or "").startswith(year)
        and all(w in (record.get("title") or record["name"]).casefold() for w in words)
    ]
    return {"page": 1, "results": found, "total_results": len(found)}


def reply(address: str, authorization: str | None) -> tuple[int, bytes, str]:
    """The status, the body and the content type for an address."""
    parts = urlsplit(address)
    if poster := re.fullmatch(r"/t/p/\w+/(fixture\d+\.jpg)", parts.path):
        return 200, POSTERS.get(poster[1], POSTERS["plain.jpg"]), "image/jpeg"
    query = {name: values[0] for name, values in parse_qs(parts.query).items()}
    path = parts.path.removeprefix("/3/")
    status, body = 200, {}
    if authorization != f"Bearer {TOKEN}":
        status, body = 401, {"status_code": 7, "success": False}
    elif path in ("search/movie", "search/collection"):
        kind = path.removeprefix("search/")
        body = search(kind, query.get("query", ""), query.get("year", ""))
    elif path in CATALOG:
        body = CATALOG[path]
    elif path != "configuration":
        status, body = 404, {"status_code": 34, "success": False}
    return status, json.dumps(body).encode(), "application/json"


class Handler(BaseHTTPRequestHandler):
    """Send the replies."""

    def do_GET(self) -> None:
        status, body, kind = reply(self.path, self.headers.get("Authorization"))
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
