---
description: Синхронизировать каталог с папкой Discogs «for sale»
---
Синхронизируй каталог кассет с папкой Discogs «for sale» строго по инструкции и схеме:

@.cursor/skills/sync-for-sale-catalog/SKILL.md
@.cursor/skills/sync-for-sale-catalog/schema.md

Дополнительные пожелания пользователя (если есть): $ARGUMENTS

Выполни полный цикл: получи список папки через `fetch_for_sale.py`, сравни id с `data/catalog.json`, обнови цены из Notes, удали снятые с продажи (не трогая ручные non-Discogs записи), добавь новые релизы с метаданными, жанрами, `added`, обложками и ссылками через `find_listen.py`, запиши `data/catalog.json` и провалидируй его. В конце дай краткую сводку: добавлено / удалено / изменения цен / listen null. Не коммить и не пушь, если об этом не попросили явно.
