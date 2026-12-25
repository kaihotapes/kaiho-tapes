---
name: sync-for-sale-catalog
description: >-
  Syncs the kaiho-tapes cassette for-sale catalog from the owner's Discogs
  collection folder "for sale": reads RUB prices from Notes, fetches release
  metadata, finds listen links (Bandcamp, YouTube, VK) and genres, writes
  data/catalog.json and cover images. Use when the user asks to update the
  catalog, sync Discogs, add tapes for sale, refresh prices, or enrich
  catalog.json.
---

# Sync for-sale catalog

Do **not** add or remove catalog items unless the user asked to sync or update the catalog.

Source of truth for *what is on sale* and *price*: Discogs collection folder **for sale**, field **Notes** (price in RUB).

Source of truth for *how a row looks*: existing entries in `data/catalog.json`. Copy that style; do not invent a new schema.

## Credentials

- Discogs token: `~/.secrets/discogs` (single line). **Never** commit it, print it, or paste it into git, chat, or files in this repo.
- Optional Brave Search API key: `~/.secrets/brave` (single line) or env `BRAVE_API_KEY`. Used by `find_listen.py` for Bandcamp/VK/web results; without it the script still works via YouTube + MusicBrainz. Optional Google CSE: `~/.secrets/google_cse` (two lines: API key, then Search engine ID / `cx`) or env `GOOGLE_CSE_KEY` + `GOOGLE_CSE_CX`.
- Username: do not hardcode. Resolve via `GET /oauth/identity`.
- Required header: `User-Agent: kaiho-tapes/1.0 +https://github.com/kaihotapes/kaiho-tapes`
- Auth: `Authorization: Discogs token=<token>`
- Rate limit: authenticated ~60 req/min. Sleep ~1s between per-release calls.

If the token file is missing, stop and tell the user.

## Helper scripts

On this Mac, `/usr/local/bin/python3` (3.7) fails Discogs HTTPS (`CERTIFICATE_VERIFY_FAILED`). Use **`/usr/bin/python3`**.

From the repo root (never logs the token):

```bash
/usr/bin/python3 .cursor/skills/sync-for-sale-catalog/scripts/fetch_for_sale.py
/usr/bin/python3 .cursor/skills/sync-for-sale-catalog/scripts/download_cover.py RELEASE_ID
/usr/bin/python3 .cursor/skills/sync-for-sale-catalog/scripts/find_listen.py RELEASE_ID
```

Use the fetch script instead of scraping Discogs HTML. Then `GET /releases/{id}` only for **new** ids (or when a field is empty and the user asked to enrich).

`find_listen.py` does the web enrichment cheaply: YouTube search, YouTube description parsing (Bandcamp/VK links), Discogs release `videos`, Discogs artist/label profile links, other releases' notes on the same label, MusicBrainz cross-check, optional Brave/CSE search, candidate scoring, and caching in `.cache/kaiho-enrich/{id}.json` (Discogs profile/sibling data in `.cache/kaiho-discogs/`). It prints compact JSON with `best`, top `candidates`, and (when profiles were checked) `profile_urls`. Use it instead of `curl`/manual scraping; pass multiple ids at once to batch. Re-run with `--refresh` after script changes or when a cached result lacks a link. Bandcamp direct requests are bot-protected (`Client Challenge`), so do not scrape Bandcamp search HTML by hand. When no Bandcamp link comes from YouTube/search, the script reads artist/label Discogs profile URLs (`https://...bandcamp.com`) and sibling releases on the same label (Bandcamp links in their Notes), then proposes album pages from the release title slug (`Agobi` → `prpluncl.bandcamp.com/album/agobi`, `Dolphin Purring` → `grogpappy.bandcamp.com/album/dolphin-purring`, `Flies Of Winter` → `babesinarmsrecords.bandcamp.com/album/flies-of-winter`), marked with signals `discogs_profile` / `slug_match`; a `best` candidate with these signals is reliable for Latin titles.

## Workflow

Copy and track:

```
- [ ] Load data/catalog.json
- [ ] Fetch Discogs "for sale" folder via the helper
- [ ] Diff ids: new / gone / still listed
- [ ] Update prices from Notes for still-listed items
- [ ] Remove items no longer in the folder (and their covers), preserving manually added non-Discogs rows
- [ ] For each NEW release only: metadata + genres + `find_listen.py` + cover
- [ ] Write catalog.json (pretty JSON, 2-space indent, trailing newline)
- [ ] Summarize: added / removed / price changes / listen still null
```

### 1. Discogs folder

1. Identity → username.
2. `GET /users/{username}/collection/folders` → folder whose name matches `for sale` (case-insensitive; also `for-sale`).
3. Paginate `GET /users/{username}/collection/folders/{id}/releases?per_page=100`.
4. Price: parse **Notes** (`field_id` 3). Notes often mix a description and a RUB amount (`…брал в 2019м…\n\n600`). Use the **last** price-like integer, not the first: a last line that is only `600` / `600р` / `200р`, otherwise the last 3–5 digit number that is **not** a year (1900–2100). If Notes is empty, keep `price: null` and warn; do not guess.

### 2. Existing items (id already in catalog.json)

- Update **only** `price` from Notes.
- Do **not** overwrite `title`, `added`, `genres`, `country`, `label`, `listen`, `review`, `image` unless the user explicitly asked to refresh that item.
- If the cover file is missing, re-download it.

### 3. Removed from "for sale"

- Sync manages only Discogs-backed rows (numeric `id`, `discogs` URL). **Never** delete or overwrite manually added non-Discogs rows (`discogs: null`, slug `id`).
- Delete the object from `catalog.json`.
- Delete `images/covers/{id}.jpg` if present.

### 4. New items — Discogs release

`GET https://api.discogs.com/releases/{id}`

Map fields using [schema.md](schema.md). Strip Discogs numeric artist suffixes: `Betty (6)` → `Betty`. Set `added` to today's date (`YYYY-MM-DD`) for every new item (including manually added non-Discogs rows).

Discogs **release `country` is the edition/label country**, not the artist’s origin. Do not copy it blindly into `country`.

- `country` = where the **artist/project** is from (city if attested).
- `label` = `{Label} ({страна лейбла})`.

Examples from this catalog: Lemones live in Brussels, tape on PMM (Russia) → `Брюссель, Бельгия` / `Post-Materialization Music (Россия)`. Ryan Garbes (Minneapolis) on PMM → `Миннеаполис, США` / same label. Гласность (Moscow) on Cruel Nature (UK) → `Москва, Россия` / `Cruel Nature Records (Великобритания)`.

### 5. New items — internet enrichment

Search the web (do not skip this for new rows):

**Genres.** Start from Discogs `styles` (not only broad `genres`). Cross-check Bandcamp tags, descriptions, reviews. Output 1–5 lowercase tags in the same language/style as the rest of the catalog (`post rock`, `post-punk`, `lo-fi`, `noise`, …). Prefer specific styles over `rock` / `electronic`.

**Country.** Artist origin in Russian, not Discogs release country. City from Bandcamp location, artist profile, or Notes (`Новосибирск, 400`). Format `Город, Страна`. Splits from different countries: `США / Россия`.

**Label.** `{Label Name} ({страна лейбла})`. Several labels, same country: `A, B (Россия)`. Self-released: keep Discogs `Not On Label (… Self-released) (Россия)`.

**Listen** (one link or `null`). Start with `find_listen.py RELEASE_ID` (cached, compact). Read only its `best`, top candidates and `profile_urls`; do not dump raw HTML into context. If scores are low, check `profile_urls` for the artist/label Bandcamp, YouTube or VK page and derive/look up the album URL from there; also run targeted manual queries — `"{artist}" "{album}" bandcamp` plus the **label** name — and open the page to check tracklist when possible. Never stop at `null` while `profile_urls` contains a Bandcamp link that matches the release title by slug.

1. Bandcamp **album** page that matches **this cassette** (same label and/or same sides/tracks). Skip “alternate version”, later remasters, and other pressings. Example: Ryan Garbes *Living Ether* — PMM tape is two long sides (`p-mm.bandcamp.com/...`), artist Bandcamp is a 9-track alt → use PMM. If artist and label pages are the same album, either is fine; prefer a stable slug over `bandcamp.com/album/-` when both exist.
2. YouTube (full album / official upload)
3. VK playlist or album (`vk.ru` / `vk.com`)

`listen.label` must be exactly `bandcamp`, `youtube`, or `вк`. If nothing reliable: `listen: null`. Never invent URLs.

**Review.** Only `https://t.me/kaihotapes/{n}` if a real post about this release exists. Otherwise `null`. Do not scrape random blogs into `review`.

**Cover.** `download_cover.py`: Discogs `images` → `type=primary`, else first image. Auth + User-Agent required. Write `images/covers/{id}.jpg`.

### 6. Write JSON

- Keep the previous order of surviving items; append new ones at the end.
- Keep `added` for existing rows unchanged; new rows get today's date.
- Validate every object against [schema.md](schema.md) before writing.
- Do not deploy or commit unless the user asked.

## Do not

- Put the Discogs token in the repo.
- Add marketplace listings (this is collection Notes, not Discogs Marketplace).
- Change site HTML/CSS/JS unless asked.
- Fill `listen` / `review` with search-result pages, Discogs, or Spotify.
