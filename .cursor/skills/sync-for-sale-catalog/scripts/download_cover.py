#!/usr/bin/env python3
"""Download Discogs primary cover to images/covers/{id}.jpg. Usage: download_cover.py RELEASE_ID [...]"""

from __future__ import annotations

import json
import ssl
import sys
import urllib.request
from pathlib import Path

TOKEN_PATH = Path.home() / ".secrets" / "discogs"
USER_AGENT = "kaiho-tapes/1.0 +https://github.com/kaihotapes/kaiho-tapes"
API = "https://api.discogs.com"
OUT = Path("images/covers")


def token() -> str:
    if not TOKEN_PATH.is_file():
        sys.exit(f"missing Discogs token file: {TOKEN_PATH}")
    value = TOKEN_PATH.read_text(encoding="utf-8").strip()
    if not value:
        sys.exit(f"empty Discogs token file: {TOKEN_PATH}")
    return value


def get(path: str, tok: str) -> dict:
    req = urllib.request.Request(
        API + path,
        headers={
            "User-Agent": USER_AGENT,
            "Authorization": f"Discogs token={tok}",
            "Accept": "application/vnd.discogs.v2.discogs+json",
        },
    )
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download(url: str, dest: Path, tok: str) -> None:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Authorization": f"Discogs token={tok}"},
    )
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
        dest.write_bytes(resp.read())


def main() -> None:
    ids = [a for a in sys.argv[1:] if a.isdigit()]
    if not ids:
        sys.exit("usage: download_cover.py RELEASE_ID [RELEASE_ID ...]")
    tok = token()
    OUT.mkdir(parents=True, exist_ok=True)
    for rid in ids:
        release = get(f"/releases/{rid}", tok)
        images = release.get("images") or []
        chosen = next((img for img in images if img.get("type") == "primary"), None)
        if chosen is None and images:
            chosen = images[0]
        uri = (chosen or {}).get("uri")
        if not uri:
            sys.exit(f"no cover image on release {rid}")
        dest = OUT / f"{rid}.jpg"
        download(uri, dest, tok)
        print(f"{dest} {dest.stat().st_size}", file=sys.stderr)


if __name__ == "__main__":
    main()
