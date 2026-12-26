# Cassette for sale — GitHub Pages

Источник данных: `data/catalog.json` (не markdown). Обложки: `images/covers/`.

## Локально

```bash
python3 -m http.server 8080
```

http://localhost:8080

## Синк каталога

В чате Kilo: `/sync-catalog` (команда из `.kilo/command/sync-catalog.md`).

Скилл агента: `.cursor/skills/sync-for-sale-catalog/`.

Discogs collection folder `for sale` → цены из Notes (₽) → `data/catalog.json` + обложки в `images/covers/`.

Дифф: удаляет снятые с продажи, добавляет новые, перечитывает цены из заметок. Жанры и ссылки на прослушивание для новых релизов ищутся в интернете (Bandcamp, YouTube, VK).

Токен Discogs: `~/.secrets/discogs` (не коммитить).

Список папки без записи в каталог:

```bash
python3 .cursor/skills/sync-for-sale-catalog/scripts/fetch_for_sale.py
```

Поиск ссылок на прослушивание и метаданных для релиза (кэширует в `.cache/kaiho-enrich/`):

```bash
/usr/bin/python3 .cursor/skills/sync-for-sale-catalog/scripts/find_listen.py RELEASE_ID
```

Опционально: ключ Brave Search API в `~/.secrets/brave` добавляет поиск по Bandcamp/VK; без ключа работают YouTube-поиск и MusicBrainz.

## GitHub Pages

Репо: `kaihotapes/kaiho-tapes` → https://kaihotapes.github.io/kaiho-tapes/
