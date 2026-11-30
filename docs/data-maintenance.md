# Data maintenance

[Back to the README](../README.md)

## Live engine vs. bundled snapshot

At runtime, `LiveDotaEngine` (`app/services/live_dota.py`) keeps hero builds, patch awareness, abilities, matchups, and the Position 1–5 Immortal Meta Tier List up to date automatically:

- **Auto-patch watcher (30m TTL):** Polls Valve's `patchnoteslist` feed (`patch_number` + `patch_timestamp`). When a new patch is detected, it hot-reloads `dotaconstants`, checks Valve's `herolist` for brand-new heroes, refreshes active Tier 1–5 neutral items from Valve's `itemlist`, scans official `patchnotes` for newly removed items, and flushes caches.
- **Live STRATZ & OpenDota intelligence (30m–2h L1+L2 TTL):** Queries pure-Immortal Ranked (`winDay` + `winHour`) role distributions over a fresh `~48–60h` post-patch window, plus role-partitioned `itemStartingPurchase`, `itemBootPurchase`, `itemFullPurchase`, `abilityMaxLevel`, `abilityMinLevel`, `talent`, and `matchUp` (`vs` + `with`) telemetry, alongside OpenDota/STRATZ post-game match analysis.
- **PostgreSQL & bundled fallback (`app/data/`):** Supabase stores `hero_stats` (refreshed daily by `/api/cron`), `chat_request_limits`, `live_api_cache` (L2 persistent JSONB cache behind `LiveDotaEngine`'s in-memory L1 cache so Vercel cold starts stay fast), and `hero_documents` (used by hybrid pgvector + keyword RAG for general Dota mechanics). The JSON files in `app/data/` also serve as the immediate startup catalog and offline fallback when upstream APIs are unreachable.

## Bundled snapshot (`app/data/`)

| File in `app/data/` | Entries | Purpose |
| --- | ---: | --- |
| `heroes.json` | 127 | Hero identifiers, attributes, roles, and base stats |
| `hero_abilities.json` | 127 | Ability keys and talent mappings by hero |
| `abilities.json` | 3,168 | Ability and numeric talent definitions |
| `ability_ids.json` | 3,208 | Numeric ability/talent ID to canonical key mapping |
| `aghs_desc.json` | 127 | Aghanim's Scepter and Shard descriptions |
| `items.json` | 522 | Item constants, components, costs, and recipes |
| `hero_builds.json` | 127 | 181 offline fallback role and playstyle build variants (4 phases) |
| `hero_matchups.json` | 127 | Offline fallback Divine/Immortal matchup summaries |
| `raw_popularity.json` | 105 | Cached OpenDota item-popularity responses (used for Mid Bottle & offline heuristics) |
| `game_mechanics.json` | 8 | Foundational high-MMR mechanics, lane economy, dispels, and patch guides |

Counts describe the checked-in **Patch 7.42a** snapshot. The bulk loader compiles two documents per hero, 166 active shop/neutral items, and 8 mechanics guides (**428 documents** total), excluding recipe-only entries, removed items, and basic components.

## Routine operations

Run scripts from the repository root with your virtual environment activated.

### Refresh stored hero statistics

```bash
python scripts/run_scraper.py
```

Requires `SUPABASE_DB_URL` and `STRATZ_API_KEY`. Updates `heroes` and `hero_stats`, keeping one statistics row per hero. The scheduled `/api/cron` route runs this same scraper and invalidates the process's 10-minute chat stats cache.

### Rebuild the PostgreSQL knowledge index

```bash
python scripts/bulk_ingest_all_dota_knowledge.py
```

Requires `SUPABASE_DB_URL` and `GOOGLE_API_KEY` (for `EMBEDDING_MODEL` vectors). **Validates local datasets first, then replaces `hero_documents` in a single transaction** protected by an advisory lock. Text is committed before batched embedding generation so keyword fallback remains intact even if embedding quota is exhausted. Vectors are tagged with `EMBEDDING_MODEL` and isolated by model name.

### Optional: refresh offline fallback files in `app/data/`

Because `LiveDotaEngine` fetches live patch, ability, and STRATZ build data automatically in memory, refreshing `app/data/` is only needed when you want to update the checked-in offline fallback snapshot in Git:

```bash
python scripts/download_bulk_constants.py
python scripts/recompute_clean_builds.py
```

After updating `app/data/`, run the offline test suite and inspect diffs before re-ingesting:

```bash
python -m unittest discover -s tests -v
git diff --stat
git diff -- app/data/
```

## Auxiliary scripts

These optional scripts are standalone CLI utilities and are not required for normal operation:

| Script | Purpose | Notes |
| --- | --- | --- |
| `fetch_hero_builds_and_matchups.py` | Downloads OpenDota item popularity and matchups into `app/data/` | Preserves curated multi-build structures and normalizes flat entries. |
| `sync_opendota_meta_and_pros.py` | Fetches OpenDota pro player match records and indexes embedded summaries | Uses shared `DotaItemGraph` (`app/services/item_graph.py`) and `app/services/embeddings.py`. |
| `sync_opendota_knowledge.py` | Fetches OpenDota items, heroes, teams, tournaments, and patch notes | Atomically replaces only its target document categories. |
| `ingest_all_heroes_rag.py` | Fetches official Valve `herodata` per hero into `hero_documents` | Embeds each hero before atomic per-hero replacement. |
| `ingest_liquipedia.py` | Fetches Liquipedia strategy sections for selected heroes | Configure a descriptive contact `User-Agent` before running. |
| `migrate_and_sync.py` | One-off legacy schema helper + STRATZ sync | Unnecessary for databases initialized with `schema.sql`. |

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `type "vector" does not exist` | Run `schema.sql` in the Supabase SQL Editor to enable `pgvector`. |
| Database connection fails | Check the pooler URI, URL-encoded password, and SSL mode (`postgresql+psycopg://`). |
| `/heroes/top` returns an empty list | Initialize `schema.sql` and run `python scripts/run_scraper.py`. |
| `/meta/tier-list` shows fallback data without win rates | Verify `STRATZ_API_KEY` is set and valid. |
| Embedding or model errors | Verify `GOOGLE_API_KEY`, `GEMINI_MODEL`, and `EMBEDDING_MODEL` quota/access. |
| Maintenance routes return HTTP 401 / 503 | Set a non-blank `CRON_SECRET` (503 when unset) and pass `Authorization: Bearer <CRON_SECRET>` (401 on mismatch). |
| Chat returns HTTP 503 after upgrade | Apply `migrations/001_security.sql` and `migrations/002_live_api_cache.sql` in Supabase. |
