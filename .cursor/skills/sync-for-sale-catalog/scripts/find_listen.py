#!/usr/bin/env python3
"""Find listen links / metadata for a Discogs release.

Usage: find_listen.py RELEASE_ID [RELEASE_ID ...] [--refresh] [--pretty] [--limit N]

Prints compact JSON per release (top web candidates + best guess). Results are
cached in .cache/kaiho-enrich/{id}.json. Works without API keys using YouTube
search, YouTube oEmbed/official descriptions, Discogs artist/label profile
links (Bandcamp), Bandcamp links in other release notes of the same label,
Discogs release videos, and MusicBrainz. Discogs profile Bandcamp links are
combined with the release title slug to propose album URLs (e.g.
prpluncl.bandcamp.com + Agobi -> /album/agobi). If a Brave Search API key
is present in ~/.secrets/brave (or BRAVE_API_KEY), Bandcamp/web search is added
automatically. Google CSE is supported via GOOGLE_CSE_KEY + GOOGLE_CSE_CX.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
CACHE_DIR = REPO / ".cache" / "kaiho-enrich"
DISCOGS_CACHE_DIR = REPO / ".cache" / "kaiho-discogs"
TOKEN_PATH = Path.home() / ".secrets" / "discogs"
BRAVE_TOKEN_PATH = Path.home() / ".secrets" / "brave"
GOOGLE_CSE_PATH = Path.home() / ".secrets" / "google_cse"
ENV_PATH = Path.home() / ".secrets" / "kaihotapes.env"
API_ERROR = None
UA_DISCOGS = "kaiho-tapes/1.0 +https://github.com/kaihotapes/kaiho-tapes"
UA_BROWSER = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
)
UA_MB = "kaiho-tapes/1.0 (https://github.com/kaihotapes/kaiho-tapes)"

NEGATIVE = (
    "remaster",
    "remastered",
    "alternate version",
    "live at",
    "live in",
    "reaction",
    "review",
    "unboxing",
    "interview",
    "teaser",
    "trailer",
    "karaoke",
    "tutorial",
    "how to",
    "shorts",
    "making of",
    "behind the scenes",
)
POSITIVE = ("full album", "full ep", "full lp", "full tape", "full stream", "premiere")


def path_token(path: Path, env: str) -> str | None:
    value = os.environ.get(env, "").strip()
    if value:
        return value
    if path.is_file():
        value = path.read_text(encoding="utf-8").strip()
        return value or None
    return None


def http_get(url: str, headers: dict, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def get_json(url: str, headers: dict, timeout: int = 30) -> dict:
    return json.loads(http_get(url, headers, timeout).decode("utf-8"))


def discogs_token() -> str:
    token = path_token(TOKEN_PATH, "DISCOGS_TOKEN")
    if not token:
        sys.exit(f"missing Discogs token file: {TOKEN_PATH}")
    return token


def fetch_release(rid: str, token: str) -> dict:
    data = get_json(
        f"https://api.discogs.com/releases/{rid}",
        {
            "User-Agent": UA_DISCOGS,
            "Authorization": f"Discogs token={token}",
            "Accept": "application/vnd.discogs.v2.discogs+json",
        },
    )
    artists = []
    artist_refs = []
    for a in data.get("artists") or []:
        name = a.get("name") or ""
        clean = re.sub(r"\s*\(\d+\)\s*$", "", name).strip()
        artists.append(clean)
        if a.get("id") and clean:
            artist_refs.append({"id": a["id"], "name": clean})
    artist = " / ".join([a for a in artists if a]) or "Various"
    tracklist = [
        (t.get("title") or "").strip()
        for t in (data.get("tracklist") or [])
        if (t.get("title") or "").strip()
    ]
    labels = []
    label_refs = []
    for lb in data.get("labels") or []:
        name = (lb.get("name") or "").strip()
        if name and name not in labels:
            labels.append(name)
        if lb.get("id") and name and all(r["id"] != lb["id"] for r in label_refs):
            label_refs.append({"id": lb["id"], "name": name})
    videos = []
    for video in data.get("videos") or []:
        uri = (video.get("uri") or "").strip()
        if uri and ("youtube.com" in uri or "youtu.be" in uri):
            videos.append(
                {
                    "uri": uri,
                    "title": (video.get("title") or "").strip(),
                    "description": (video.get("description") or "").strip(),
                    "duration": video.get("duration") or 0,
                }
            )
    return {
        "id": str(rid),
        "artist": artist,
        "title": (data.get("title") or "").strip(),
        "year": data.get("year") or None,
        "released": data.get("released") or None,
        "country": data.get("country") or None,
        "labels": labels,
        "label_refs": label_refs,
        "artist_refs": artist_refs,
        "genres": data.get("genres") or [],
        "styles": data.get("styles") or [],
        "tracklist": tracklist,
        "notes": data.get("notes") or "",
        "videos": videos,
        "uri": data.get("uri") or f"https://www.discogs.com/release/{rid}",
        "formats": [
            {
                "name": f.get("name"),
                "descriptions": f.get("descriptions") or [],
            }
            for f in (data.get("formats") or [])
        ],
    }


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", html.unescape(text or "")).lower()
    text = text.replace("ё", "е")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> set[str]:
    stop = {"the", "and", "a", "an", "of", "in", "on", "for", "to", "ва", "и"}
    return {t for t in norm(text).split() if len(t) > 1 and t not in stop}


def title_tokens_list(text: str) -> list[str]:
    return norm(text).split()


def contains_phrase(haystack_norm: str, phrase: str) -> bool:
    p = norm(phrase)
    return bool(p) and p in haystack_norm


def find_urls(text: str, host: str) -> list[str]:
    found = re.findall(r"https?://[^\s\"'<>]+", text or "")
    out = []
    for url in found:
        url = url.rstrip(".,);]")
        if host in url.lower() and url not in out:
            out.append(url)
    return out


def extract_urls(text: str) -> list[str]:
    found = re.findall(r"https?://[^\s\"'<>]+", text or "")
    out = []
    for url in found:
        url = url.rstrip(".,);]")
        if url not in out:
            out.append(url)
    return out


def fetch_discogs_profile_urls(kind: str, entity_id, token: str) -> list[str]:
    """Read urls/profile links from a Discogs artist or label (cached)."""
    cache_path = DISCOGS_CACHE_DIR / f"{kind}-{entity_id}.json"
    info = None
    if cache_path.is_file():
        try:
            info = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            info = None
    if info is None:
        try:
            data = get_json(
                f"https://api.discogs.com/{kind}s/{entity_id}",
                {
                    "User-Agent": UA_DISCOGS,
                    "Authorization": f"Discogs token={token}",
                    "Accept": "application/vnd.discogs.v2.discogs+json",
                },
                timeout=45,
            )
        except Exception:
            return []
        info = {
            "urls": data.get("urls") or [],
            "profile": data.get("profile") or "",
        }
        try:
            DISCOGS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps(info, ensure_ascii=False) + "\n", encoding="utf-8"
            )
        except Exception:
            pass
        time.sleep(1.1)
    urls = list(info.get("urls") or [])
    for url in extract_urls(info.get("profile") or ""):
        if url not in urls:
            urls.append(url)
    return urls


def fetch_label_sibling_bandcamp_urls(
    label_id, token: str, exclude_rid: str | None = None, max_releases: int = 8
) -> list[str]:
    """Find Bandcamp URLs mentioned in other releases on the same Discogs label."""
    cache_path = DISCOGS_CACHE_DIR / f"label-bandcamp-{label_id}.json"
    if cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            urls = cached.get("urls") or []
            if urls:
                return urls
        except Exception:
            pass
    url = (
        f"https://api.discogs.com/labels/{label_id}/releases?"
        + urllib.parse.urlencode(
            {"per_page": max_releases, "sort": "year", "sort_order": "desc"}
        )
    )
    try:
        data = get_json(
            url,
            {
                "User-Agent": UA_DISCOGS,
                "Authorization": f"Discogs token={token}",
                "Accept": "application/vnd.discogs.v2.discogs+json",
            },
            timeout=45,
        )
    except Exception:
        return []
    urls: list[str] = []
    for row in (data.get("releases") or [])[:max_releases]:
        rid = row.get("id")
        if not rid or str(rid) == str(exclude_rid):
            continue
        try:
            release = get_json(
                f"https://api.discogs.com/releases/{rid}",
                {
                    "User-Agent": UA_DISCOGS,
                    "Authorization": f"Discogs token={token}",
                    "Accept": "application/vnd.discogs.v2.discogs+json",
                },
                timeout=45,
            )
        except Exception:
            continue
        time.sleep(1.1)
        for link in extract_urls(release.get("notes") or ""):
            host = (urllib.parse.urlparse(link).netloc or "").lower()
            if host.endswith(".bandcamp.com") and link not in urls:
                urls.append(link)
    if urls:
        try:
            DISCOGS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps({"urls": urls}, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except Exception:
            pass
    return urls


def bandcamp_slug_variants(title: str) -> list[str]:
    """Likely Bandcamp album slugs from a release title (ASCII/Latin only)."""

    def latin_only(value: str) -> bool:
        value = unicodedata.normalize("NFKD", html.unescape(value or ""))
        return not any(
            ch.isalpha() and ord(ch) > 127
            for ch in value
            if not unicodedata.combining(ch)
        )

    def slugify(value: str) -> str:
        value = unicodedata.normalize("NFKD", html.unescape(value or ""))
        value = "".join(ch for ch in value if not unicodedata.combining(ch))
        value = value.lower().replace("'", "").replace("’", "")
        value = re.sub(r"[^a-z0-9]+", "-", value)
        return value.strip("-")

    raw = (title or "").strip()
    if not latin_only(raw):
        return []
    variants: list[str] = []

    def add(value: str) -> None:
        value = slugify(value)
        if value and value not in variants:
            variants.append(value)

    add(raw)
    add(re.sub(r"\s*[\(\[][^\)\]]*[\)\]]\s*", " ", raw))
    if "&" in raw:
        add(raw.replace("&", " and "))
    for sep in (" - ", ": ", " / "):
        if sep in raw:
            add(raw.split(sep, 1)[0])
    return variants


def bandcamp_bases(urls: list[str]) -> list[str]:
    out = []
    for url in urls:
        try:
            parsed = urllib.parse.urlparse(url if "//" in url else "https://" + url)
        except Exception:
            continue
        host = (parsed.netloc or "").lower().split("@")[-1].split(":")[0]
        if host.startswith("www."):
            host = host[4:]
        if not host.endswith(".bandcamp.com") or host in {"bandcamp.com", "daily.bandcamp.com"}:
            continue
        base = f"https://{host}"
        if base not in out:
            out.append(base)
    return out


def direct_bandcamp_albums(urls: list[str]) -> list[str]:
    out = []
    for url in urls:
        try:
            parsed = urllib.parse.urlparse(url)
        except Exception:
            continue
        host = (parsed.netloc or "").lower()
        if "bandcamp.com" not in host:
            continue
        if "/album/" not in parsed.path and "/track/" not in parsed.path:
            continue
        clean = url.split("?")[0].split("#")[0].rstrip("/")
        if clean.startswith("http://"):
            clean = "https://" + clean[len("http://") :]
        if clean not in out:
            out.append(clean)
    return out


def coverage(wanted: set[str], have: set[str]) -> float:
    if not wanted:
        return 0.0
    return len(wanted & have) / len(wanted)


def score_candidate(target: dict, cand: dict) -> tuple[int, list[str]]:
    title = cand.get("title") or ""
    desc = cand.get("description") or ""
    url = cand.get("url") or ""
    url_slug = urllib.parse.unquote(urllib.parse.urlparse(url).path).replace("-", " ").replace("/", " ")
    head = norm(title + " " + url_slug)
    hay = norm(title + " " + desc + " " + url)
    head_tokens = tokens(title + " " + url_slug)
    desc_tokens = tokens(desc)

    t_tokens = tokens(target["artist"] + " " + target["title"])
    overlap = coverage(t_tokens, head_tokens | desc_tokens)
    score = overlap * 40
    signals = []

    artist_tokens = tokens(target["artist"])
    artist_ok = contains_phrase(head, target["artist"]) or (
        artist_tokens and coverage(artist_tokens, head_tokens) >= 0.75
    )
    title_tokens = {t for t in title_tokens_list(target["title"]) if not t.isdigit()}
    title_ok = contains_phrase(head, target["title"]) or (
        title_tokens and coverage(title_tokens, head_tokens) >= 0.7
    )
    if artist_ok and title_ok:
        score += 25
        signals.append("artist+title")
    elif title_ok:
        score += 15
        signals.append("title")
    elif artist_ok:
        score += 8
        signals.append("artist")
    elif contains_phrase(norm(desc), target["artist"]) and contains_phrase(norm(desc), target["title"]):
        score += 4
        signals.append("desc_match")

    for label in target["labels"]:
        clean = re.sub(r"\s*\(.*?\)\s*", "", label).strip()
        if clean and (contains_phrase(hay, clean) or contains_phrase(hay, label)):
            score += 8
            signals.append("label")
            break

    found_tracks = 0
    for track in target["tracklist"][:12]:
        if len(tokens(track)) >= 2 and contains_phrase(hay, track):
            found_tracks += 1
    if found_tracks:
        score += min(15, found_tracks * 4)
        signals.append(f"tracks:{found_tracks}")

    length = cand.get("length") or 0
    title_l = norm(title)
    if any(p in title_l for p in POSITIVE):
        score += 10
        signals.append("full_album")
    if length >= 900:
        score += 8
        signals.append("long")
    elif length and target["tracklist"] and length >= 60 * max(1, min(len(target["tracklist"]), 6) - 1):
        score += 5
        signals.append("duration_ok")
    if 0 < length < 60:
        score -= 30
        signals.append("short")
    elif 0 < length < 120:
        score -= 10

    if any(p in title_l for p in NEGATIVE):
        score -= 35
        signals.append("negative")

    if (cand.get("channel") or "").endswith("- Topic"):
        score -= 10
        signals.append("topic_track")

    if cand.get("label") == "bandcamp":
        score += 10
        signals.append("bandcamp")

    if cand.get("origin") == "discogs_bandcamp_profile":
        score += 30
        signals.append("discogs_profile")
        if cand.get("slug_exact"):
            score += 10
            signals.append("slug_match")

    score = int(max(0, min(100, round(score))))
    return score, signals


def youtube_search(query: str, limit: int = 6) -> list[dict]:
    url = (
        "https://www.youtube.com/results?"
        + urllib.parse.urlencode({"search_query": query})
    )
    try:
        page = http_get(url, {"User-Agent": UA_BROWSER, "Accept-Language": "en-US,en;q=0.9"})
    except Exception:
        return []
    text = page.decode("utf-8", errors="replace")
    m = re.search(r"var ytInitialData = (\{.+?\});</script>", text)
    if not m:
        m = re.search(r"ytInitialData = (\{.+?\});</script>", text)
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except Exception:
        return []
    out: list[dict] = []

    def walk(node):
        if isinstance(node, dict):
            if "videoRenderer" in node:
                vr = node["videoRenderer"]
                vid = vr.get("videoId")
                if vid:
                    title = "".join(r.get("text", "") for r in (vr.get("title") or {}).get("runs") or [])
                    if not title:
                        title = (vr.get("title") or {}).get("simpleText") or ""
                    owner = "".join(
                        r.get("text", "")
                        for r in (vr.get("ownerText") or vr.get("longBylineText") or {}).get("runs")
                        or []
                    )
                    length_text = (vr.get("lengthText") or {}).get("simpleText") or ""
                    length = 0
                    parts = [int(p) for p in re.findall(r"\d+", length_text)]
                    for p in parts:
                        length = length * 60 + p
                    out.append(
                        {
                            "label": "youtube",
                            "url": f"https://www.youtube.com/watch?v={vid}",
                            "title": title.strip(),
                            "channel": owner.strip(),
                            "length": length,
                        }
                    )
            for value in node.values():
                if len(out) < limit * 4:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                if len(out) < limit * 4:
                    walk(item)

    walk(data)
    seen = set()
    uniq = []
    for item in out:
        if item["url"] in seen:
            continue
        seen.add(item["url"])
        uniq.append(item)
        if len(uniq) >= limit:
            break
    return uniq


def youtube_details(cand: dict) -> dict:
    try:
        page = http_get(
            cand["url"], {"User-Agent": UA_BROWSER, "Accept-Language": "en-US,en;q=0.9"}
        ).decode("utf-8", errors="replace")
    except Exception:
        return cand
    m = re.search(r'"ownerChannelName":"([^"]+)"', page)
    if m:
        cand["channel"] = m.group(1)
    m = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', page)
    if m:
        try:
            cand["description"] = json.loads('"' + m.group(1) + '"')[:4000]
        except Exception:
            pass
    m = re.search(r'"lengthSeconds":"(\d+)"', page)
    if m:
        cand["length"] = int(m.group(1))
    m = re.search(r'<title>([^<]+)</title>', page)
    if m:
        cand["page_title"] = html.unescape(m.group(1)).replace(" - YouTube", "").strip()
    return cand


def musicbrainz_lookup(target: dict) -> dict | None:
    query = f'release:"{target["title"]}" AND artist:"{target["artist"]}"'
    url = (
        "https://musicbrainz.org/ws/2/release-group/?"
        + urllib.parse.urlencode({"query": query, "fmt": "json", "limit": 3})
    )
    data = None
    for attempt in range(2):
        try:
            data = get_json(url, {"User-Agent": UA_MB}, timeout=20)
            break
        except Exception:
            if attempt == 0:
                time.sleep(1.5)
    if data is None:
        return None
    groups = data.get("release-groups") or []
    if not groups:
        return None
    best = groups[0]
    if int(best.get("score") or 0) < 70:
        return None
    artists = [
        re.sub(r"\s*\(\d+\)\s*$", "", (a.get("name") or "")).strip()
        for a in (best.get("artist-credit") or [])
        if isinstance(a, dict)
    ]
    return {
        "id": best.get("id"),
        "title": best.get("title"),
        "date": best.get("first-release-date"),
        "type": best.get("primary-type"),
        "secondary": best.get("secondary-types") or [],
        "artists": [a for a in artists if a],
        "score": best.get("score"),
    }


def brave_token() -> str | None:
    token = path_token(BRAVE_TOKEN_PATH, "BRAVE_API_KEY")
    if token:
        return token
    env = env_file()
    for name in ("BRAVE_API_KEY", "BRAVE_SEARCH_API_KEY", "BRAVE_KEY"):
        if env.get(name):
            return env[name]
    return None


def brave_search(query: str) -> list[dict]:
    token = brave_token()
    if not token:
        return []
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(
        {"q": query, "count": 8}
    )
    global API_ERROR
    try:
        data = get_json(url, {"X-Subscription-Token": token, "Accept": "application/json"}, 25)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        API_ERROR = f"brave: HTTP {exc.code}: {body}"
        return []
    except Exception as exc:
        API_ERROR = f"brave: {exc.__class__.__name__}: {exc}"
        return []
    out = []
    for item in (data.get("web") or {}).get("results") or []:
        link = item.get("url") or ""
        host = urllib.parse.urlparse(link).netloc.lower()
        label = None
        if "bandcamp.com" in host:
            label = "bandcamp"
        elif "youtube.com" in host or "youtu.be" in host:
            label = "youtube"
        elif "vk.com" in host or "vk.ru" in host:
            label = "вк"
        if not label:
            continue
        out.append(
            {
                "label": label,
                "url": link,
                "title": (item.get("title") or "").strip(),
                "description": (item.get("description") or "")[:500],
                "channel": host,
                "length": 0,
            }
        )
    return out


def env_file() -> dict:
    values = {}
    if ENV_PATH.is_file():
        for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def google_cse_creds() -> tuple[str, str] | None:
    env = env_file()
    key = (
        os.environ.get("GOOGLE_CSE_KEY")
        or os.environ.get("GOOGLE_API_KEY")
        or env.get("GOOGLE_CSE_KEY")
        or env.get("GOOGLE_API_KEY")
        or ""
    ).strip()
    cx = (
        os.environ.get("GOOGLE_CSE_CX")
        or os.environ.get("GOOGLE_CX")
        or env.get("GOOGLE_CSE_CX")
        or env.get("GOOGLE_CX")
        or ""
    ).strip()
    if key and cx:
        return key, cx
    if GOOGLE_CSE_PATH.is_file():
        lines = [
            ln.strip()
            for ln in GOOGLE_CSE_PATH.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        if len(lines) >= 2:
            return lines[0], lines[1]
    return None


def google_cse_search(query: str) -> list[dict]:
    creds = google_cse_creds()
    if not creds:
        return []
    key, cx = creds
    url = "https://www.googleapis.com/customsearch/v1?" + urllib.parse.urlencode(
        {"key": key, "cx": cx, "q": query, "num": 8}
    )
    global API_ERROR
    try:
        data = get_json(url, {"Accept": "application/json"}, 25)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:400].replace(key, "***")
        message = body
        try:
            message = json.loads(body)["error"]["message"]
        except Exception:
            pass
        API_ERROR = f"google_cse: HTTP {exc.code}: {message}"
        return []
    except Exception as exc:
        API_ERROR = f"google_cse: {exc.__class__.__name__}: {exc}"
        return []
    out = []
    for item in data.get("items") or []:
        link = item.get("link") or ""
        host = urllib.parse.urlparse(link).netloc.lower()
        label = None
        if "bandcamp.com" in host:
            label = "bandcamp"
        elif "youtube.com" in host or "youtu.be" in host:
            label = "youtube"
        elif "vk.com" in host or "vk.ru" in host:
            label = "вк"
        if not label:
            continue
        out.append(
            {
                "label": label,
                "url": link,
                "title": (item.get("title") or "").strip(),
                "description": (item.get("snippet") or "")[:500],
                "channel": host,
                "length": 0,
            }
        )
    return out


def dedupe_candidates(candidates: list[dict]) -> list[dict]:
    seen = {}
    for cand in candidates:
        url = cand.get("url")
        if not url:
            continue
        key = url.split("&")[0]
        if key in seen:
            old = seen[key]
            if len(cand.get("description") or "") > len(old.get("description") or ""):
                old.update({k: v for k, v in cand.items() if v})
            continue
        seen[key] = cand
    return list(seen.values())


def compact_candidate(cand: dict) -> dict:
    out = {
        "listen": cand["label"],
        "url": cand["url"],
        "title": (cand.get("title") or "")[:140],
        "score": cand["score"],
        "signals": cand["signals"],
    }
    if cand.get("channel"):
        out["channel"] = cand["channel"][:80]
    if cand.get("length"):
        out["length"] = cand["length"]
    return out


def enrich(rid: str, token: str, limit: int = 5) -> dict:
    global API_ERROR
    API_ERROR = None
    target = fetch_release(rid, token)
    time.sleep(0.7)

    artist = target["artist"]
    title = target["title"]
    label_query = " ".join(target["labels"][:1])
    queries = [f"{artist} {title}"]
    if label_query:
        queries.append(f"{artist} {title} {label_query}")

    candidates: list[dict] = []
    search_api_used = None

    for video in target.get("videos") or []:
        candidates.append(
            {
                "label": "youtube",
                "url": video["uri"],
                "title": video.get("title") or target["title"],
                "description": video.get("description") or "",
                "channel": "discogs_video",
                "length": video.get("duration") or 0,
            }
        )

    for qi, query in enumerate(queries[:2]):
        if qi > 0:
            strong = any(
                score_candidate(target, c)[0] >= 55
                for c in candidates
                if c["label"] == "youtube"
            )
            if strong:
                break
            time.sleep(0.7)
        yt = youtube_search(query, limit=6 if qi == 0 else 3)
        candidates.extend(yt)

    # Enrich top YouTube candidates with descriptions (bandcamp/vk links, tracks)
    yt_cands = [c for c in candidates if c["label"] == "youtube"][:5]
    for cand in yt_cands:
        prelim, _ = score_candidate(target, cand)
        youtube_details(cand)
        time.sleep(0.5)
        if prelim < 35:
            continue
        desc = cand.get("description") or ""
        for bc_url in find_urls(desc, "bandcamp.com")[:2]:
            candidates.append(
                {
                    "label": "bandcamp",
                    "url": bc_url,
                    "title": cand.get("page_title") or cand.get("title") or "",
                    "description": desc[:800],
                    "channel": "from_youtube_desc",
                    "length": cand.get("length") or 0,
                }
            )
        for vk_url in find_urls(desc, "vk.com")[:1] + find_urls(desc, "vk.ru")[:1]:
            candidates.append(
                {
                    "label": "вк",
                    "url": vk_url,
                    "title": cand.get("page_title") or cand.get("title") or "",
                    "description": desc[:800],
                    "channel": "from_youtube_desc",
                    "length": 0,
                }
            )

    # Optional search APIs for Bandcamp/VK/youtube outside YT search
    brave_q = f'"{artist}" "{title}" bandcamp'
    if brave_token():
        search_api_used = "brave"
        candidates.extend(brave_search(brave_q))
        candidates.extend(brave_search(f'site:vk.com "{artist}" "{title}"'))
    elif google_cse_creds():
        search_api_used = "google_cse"
        candidates.extend(google_cse_search(brave_q + " OR youtube OR vk"))

    has_good_bandcamp = any(
        c["label"] == "bandcamp" and score_candidate(target, c)[0] >= 55
        for c in candidates
    )
    profile_urls: list[str] = []
    if not has_good_bandcamp:
        note_urls: list[str] = []
        label_urls: list[str] = []
        artist_urls: list[str] = []

        def add_url(bucket: list[str], url: str) -> None:
            if url and url not in bucket:
                bucket.append(url)
            if url and url not in profile_urls:
                profile_urls.append(url)

        for url in extract_urls(target.get("notes") or ""):
            add_url(note_urls, url)
        for ref in (target.get("label_refs") or [])[:4]:
            if (ref.get("name") or "").startswith("Not On Label"):
                continue
            for url in fetch_discogs_profile_urls("label", ref["id"], token):
                add_url(label_urls, url)
        for ref in (target.get("artist_refs") or [])[:4]:
            for url in fetch_discogs_profile_urls("artist", ref["id"], token):
                add_url(artist_urls, url)

        sibling_urls: list[str] = []
        if not bandcamp_bases(label_urls + artist_urls + note_urls):
            for ref in (target.get("label_refs") or [])[:2]:
                if (ref.get("name") or "").startswith("Not On Label"):
                    continue
                sibling_urls = fetch_label_sibling_bandcamp_urls(
                    ref["id"], token, exclude_rid=target["id"]
                )
                if bandcamp_bases(sibling_urls):
                    break

        seen_bandcamp = set()
        for url in direct_bandcamp_albums(label_urls + artist_urls + note_urls):
            if url in seen_bandcamp:
                continue
            seen_bandcamp.add(url)
            candidates.append(
                {
                    "label": "bandcamp",
                    "url": url,
                    "title": target["title"],
                    "description": "Linked from Discogs artist/label profile",
                    "channel": "discogs_profile",
                    "length": 0,
                    "origin": "discogs_profile_link",
                }
            )
        slug_variants = bandcamp_slug_variants(target["title"])
        for base in bandcamp_bases(label_urls + artist_urls + note_urls + sibling_urls):
            for idx, slug in enumerate(slug_variants):
                url = f"{base}/album/{slug}"
                if url in seen_bandcamp:
                    continue
                seen_bandcamp.add(url)
                candidates.append(
                    {
                        "label": "bandcamp",
                        "url": url,
                        "title": target["title"],
                        "description": f"Discogs profile Bandcamp link: {base}",
                        "channel": "discogs_profile",
                        "length": 0,
                        "origin": "discogs_bandcamp_profile",
                        "slug_exact": idx == 0,
                    }
                )

    candidates = dedupe_candidates(candidates)
    scored = []
    for cand in candidates:
        if cand["label"] == "youtube" and not cand.get("description"):
            # details were fetched only for top candidates; score without desc first
            pass
        score, signals = score_candidate(target, cand)
        cand["score"] = score
        cand["signals"] = signals
        scored.append(cand)
    scored = [c for c in scored if c["score"] >= 20]
    scored.sort(key=lambda c: (-c["score"], c["label"] != "bandcamp", len(c.get("title") or "")))
    top = [compact_candidate(c) for c in scored[:limit]]
    best = top[0] if top and top[0]["score"] >= 55 else None

    time.sleep(1.1)
    mb = musicbrainz_lookup(target)

    result = {
        "id": target["id"],
        "release": f'{artist} - {title}',
        "year": target["year"],
        "country": target["country"],
        "labels": target["labels"],
        "styles": target["styles"],
        "tracks": len(target["tracklist"]),
        "search_api": search_api_used,
        "best": best,
        "candidates": top,
        "musicbrainz": mb,
    }
    if profile_urls:
        result["profile_urls"] = profile_urls[:15]
    if API_ERROR:
        result["search_api_error"] = API_ERROR
    return result


def main() -> None:
    args = sys.argv[1:]
    refresh = "--refresh" in args
    pretty = "--pretty" in args
    limit = 5
    ids = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1])
            i += 2
            continue
        if arg in ("--refresh", "--pretty"):
            i += 1
            continue
        if arg.isdigit():
            ids.append(arg)
        i += 1
    if not ids:
        sys.exit("usage: find_listen.py RELEASE_ID [RELEASE_ID ...] [--refresh] [--pretty] [--limit N]")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    token = discogs_token()
    results = []
    for rid in ids:
        cache_path = CACHE_DIR / f"{rid}.json"
        if cache_path.is_file() and not refresh:
            try:
                results.append(json.loads(cache_path.read_text(encoding="utf-8")))
                continue
            except Exception:
                pass
        result = enrich(rid, token, limit=limit)
        cache_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        results.append(result)
        if len(ids) > 1:
            time.sleep(1)

    sep = None if pretty else (",", ":")
    indent = 2 if pretty else None
    if len(results) == 1:
        json.dump(results[0], sys.stdout, ensure_ascii=False, indent=indent, separators=sep)
    else:
        json.dump(results, sys.stdout, ensure_ascii=False, indent=indent, separators=sep)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
