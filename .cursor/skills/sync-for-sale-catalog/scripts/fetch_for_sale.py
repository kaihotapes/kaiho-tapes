#!/usr/bin/env python3
"""Dump Discogs collection folder 'for sale' as JSON (stdout). Token is never printed."""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN_PATH = Path.home() / ".secrets" / "discogs"
USER_AGENT = "kaiho-tapes/1.0 +https://github.com/kaihotapes/kaiho-tapes"
API = "https://api.discogs.com"
FOLDER_ALIASES = {"for sale", "for-sale", "forsale"}


def token() -> str:
    if not TOKEN_PATH.is_file():
        sys.exit(f"missing Discogs token file: {TOKEN_PATH}")
    value = TOKEN_PATH.read_text(encoding="utf-8").strip()
    if not value:
        sys.exit(f"empty Discogs token file: {TOKEN_PATH}")
    return value


def api_get(path: str, tok: str, params: dict | None = None) -> dict:
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Authorization": f"Discogs token={tok}",
            "Accept": "application/vnd.discogs.v2.discogs+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        sys.exit(f"Discogs HTTP {exc.code} {path}: {body}")


def notes_text(notes) -> str:
    if notes is None:
        return ""
    if isinstance(notes, str):
        return notes
    if isinstance(notes, list):
        parts = []
        for note in notes:
            if isinstance(note, dict):
                if note.get("field_id") in (None, 3):
                    parts.append(str(note.get("value") or ""))
            else:
                parts.append(str(note))
        return "\n".join(parts)
    return str(notes)


def parse_price(notes) -> int | None:
    """Price is the Notes integer in RUB. Prefer a last-line amount; skip years."""
    blob = notes_text(notes).strip()
    if not blob:
        return None
    lines = [ln.strip() for ln in blob.splitlines() if ln.strip()]
    last_line = re.compile(r"^(\d{3,5})\s*(?:р(?:уб)?\.?|₽)?$", re.I)
    for line in reversed(lines):
        match = last_line.fullmatch(line)
        if match:
            return int(match.group(1))
    inline = re.compile(r"(\d{3,5})\s*(?:р(?:уб)?\.?|₽)?", re.I)
    candidates = []
    for match in inline.finditer(blob):
        value = int(match.group(1))
        if 1900 <= value <= 2100:
            continue
        candidates.append(value)
    return candidates[-1] if candidates else None


def find_folder(folders: list[dict]) -> dict:
    for folder in folders:
        name = str(folder.get("name") or "").strip().lower()
        if name in FOLDER_ALIASES:
            return folder
    names = [f.get("name") for f in folders]
    sys.exit(f'no collection folder named "for sale"; got {names!r}')


def main() -> None:
    tok = token()
    me = api_get("/oauth/identity", tok)
    username = me.get("username")
    if not username:
        sys.exit("Discogs identity has no username")

    folders = api_get(f"/users/{urllib.parse.quote(username)}/collection/folders", tok).get(
        "folders", []
    )
    folder = find_folder(folders)
    fields = api_get(f"/users/{urllib.parse.quote(username)}/collection/fields", tok)

    releases: list[dict] = []
    page = 1
    pages = 1
    while page <= pages:
        data = api_get(
            f"/users/{urllib.parse.quote(username)}/collection/folders/{folder['id']}/releases",
            tok,
            {"page": page, "per_page": 100, "sort": "added", "sort_order": "asc"},
        )
        pages = int((data.get("pagination") or {}).get("pages") or 1)
        for row in data.get("releases") or []:
            info = row.get("basic_information") or {}
            notes = row.get("notes")
            rid = info.get("id") or row.get("id")
            artists = [
                re.sub(r"\s*\(\d+\)\s*$", "", a.get("name") or "")
                for a in (info.get("artists") or [])
            ]
            releases.append(
                {
                    "id": str(rid),
                    "instance_id": row.get("instance_id"),
                    "date_added": row.get("date_added"),
                    "title": info.get("title"),
                    "artists": artists,
                    "year": info.get("year") or None,
                    "labels": [lb.get("name") for lb in (info.get("labels") or [])],
                    "genres": info.get("genres") or [],
                    "styles": info.get("styles") or [],
                    "cover_image": info.get("cover_image"),
                    "thumb": info.get("thumb"),
                    "resource_url": info.get("resource_url"),
                    "uri": info.get("uri")
                    or (f"https://www.discogs.com/release/{rid}" if rid else None),
                    "notes": notes,
                    "price": parse_price(notes),
                }
            )
        page += 1
        if page <= pages:
            time.sleep(1)

    json.dump(
        {
            "username": username,
            "folder": {"id": folder.get("id"), "name": folder.get("name"), "count": folder.get("count")},
            "fields": fields,
            "releases": releases,
        },
        sys.stdout,
        ensure_ascii=False,
        indent=2,
    )
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
