# catalog.json schema

Array of objects. Site fields are read in `app.js`.

```json
{
  "id": "5119677",
  "title": "Bomg - Polynseeds",
  "discogs": "https://www.discogs.com/release/5119677-Bomg-Polynseeds",
  "genres": ["doom metal", "psychedelic rock", "stoner rock"],
  "year": 2013,
  "country": "Киев, Украина",
  "label": "Freak Friendly D.I.Y. (Украина)",
  "price": 800,
  "listen": {
    "label": "bandcamp",
    "url": "https://bomg.bandcamp.com/album/polynseeds"
  },
  "image": "images/covers/5119677.jpg",
  "review": "https://t.me/kaihotapes/13"
}
```

| Field | Type | Rules |
|---|---|---|
| `id` | string | Discogs release id; for non-Discogs cassettes use a stable lowercase slug |
| `title` | string | `{Artist} - {Release}`. Splits: `A / B - Title`. Compilations: `Various - Title`. Drop `(N)` artist disambiguators |
| `added` | string | Date added to catalog, `YYYY-MM-DD` (site sorts by it, newest first) |
| `discogs` | string \| null | Canonical release URL from API `uri`; `null` if the cassette is not on Discogs |
| `genres` | string[] | lowercase; 1–5 (may be `[]` for a manually added cassette with unknown genre); catalog style (`post rock` with a space, `post-punk` with a hyphen, `lo-fi`) |
| `year` | number \| omit | Release year |
| `country` | string | Russian. Optional city prefix. Country map below |
| `label` | string \| null | `Name (Страна)` — country of the **label**, in Russian; `null` if unknown / non-Discogs |
| `price` | number \| null | Integer RUB from Discogs Notes |
| `listen` | `{label, url}` \| null | `label`: `bandcamp` \| `youtube` \| `вк` |
| `image` | string \| null | `images/covers/{id}.jpg`; `null` renders the cover fallback |
| `review` | string \| null | Telegram post on `t.me/kaihotapes` only |

Non-Discogs rows (`discogs: null`, slug `id`) are manual catalog entries. They are not part of the Discogs "for sale" folder and must be preserved as-is by sync operations.

## Country names (Discogs → catalog)

| Discogs | Catalog |
|---|---|
| Russia | Россия |
| Ukraine | Украина |
| UK / United Kingdom / UK & Europe | Великобритания |
| US / USA / United States | США |
| France | Франция |
| Germany | Германия |
| Belgium | Бельгия |
| Italy | Италия |
| Japan | Япония |
| Australia | Австралия |
| Turkey | Турция |
| Sweden | Швеция |
| Poland | Польша |
| Belarus | Беларусь |
| Netherlands / The Netherlands | Нидерланды |
| Canada | Канада |
| Spain | Испания |
| Finland | Финляндия |
| Norway | Норвегия |
| Denmark | Дания |
| Czech Republic / Czechia | Чехия |

If missing, translate to the usual Russian exonym; do not leave English.

## Genre spelling already in the catalog

Reuse these strings when they fit: `ambient`, `atmospheric black metal`, `avantgarde`, `dark ambient`, `depressive black metal`, `doom metal`, `dub`, `electro`, `experimental`, `folk rock`, `garage punk`, `hardcore`, `hip hop`, `indie rock`, `industrial`, `lo-fi`, `musique concrète`, `new age`, `new wave`, `noise`, `noise rock`, `post rock`, `post-punk`, `prog rock`, `psychedelic rock`, `punk`, `rhythmic noise`, `rock`, `shoegaze`, `sound art`, `sound collage`, `stoner rock`, `synth-pop`, `techno`.

## Listen examples

- bandcamp: `https://bomg.bandcamp.com/album/polynseeds`
- youtube: `https://www.youtube.com/watch?v=wkBd2ZLGyfU`
- вк: `https://vk.ru/music/playlist/...`
