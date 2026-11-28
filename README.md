<p align="center">
  <img src="docs/assets/banner.svg" alt="AI Dota 2 Tracker — live Immortal builds, draft counters, and meta analytics" width="100%">
</p>

<h1 align="center">AI Dota 2 Tracker</h1>

<p align="center">
  A live Dota 2 assistant and Immortal meta tracker powered by Gemini tool-calling, real-time STRATZ Divine/Immortal telemetry, official Valve patch feeds, and hybrid pgvector retrieval.
</p>

<p align="center">
  <a href="https://ai-dota-chatbot.vercel.app/"><strong>Try the live demo</strong></a>
  &nbsp;·&nbsp;
  <a href="https://ai-dota-chatbot.vercel.app/docs">API docs</a>
  &nbsp;·&nbsp;
  <a href="#quick-start">Run locally</a>
</p>

<p align="center">
  <a href="https://github.com/djzap47/ai-dota-chatbot/actions/workflows/ci.yml"><img src="https://github.com/djzap47/ai-dota-chatbot/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12 and newer">
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL with pgvector">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-e3b675" alt="MIT license"></a>
</p>

## What it does

- **Zero-touch live Immortal builds & auto-patch detection.** `LiveDotaEngine` (`app/services/live_dota.py`) polls Valve's official patch feed every 30 minutes, hot-reloads hero/item catalogs when new patches release, and clusters real-time STRATZ Divine/Immortal role-specific item paths (Positions 1–5) with purchase minute timings and automatic multi-build splits (e.g. `Battle Fury` vs `Mjollnir`).
- **Multi-turn memory & situational draft counter-itemizer.** Follow-up questions retain conversation context across turns and dynamically inspect enemy heroes' abilities (evasion, breakable passives, BKB-piercing lockdown, dispellable silences, high sustain, illusions) plus live STRATZ matchup win rates to recommend counter-items.
- **Visual Pro-Tracker Web UI.** Renders inline visual build cards with official Valve hero/item icons, `~Xm` timing badges, multi-variant tabs, situational enemy counter strips, and a live Position 1–5 Immortal Meta Tier List sidebar.
- **Live Valve hero, item, and patch intelligence.** Fetches up-to-date abilities, cooldowns, Aghanim's Scepter/Shard upgrades, exact numeric Talent Trees, item crafting recipes, removed-item notices, and official patch notes, backed by offline bundled datasets.
- **Hybrid Dota mechanics retrieval.** Combines keyword matching with 768-dimensional pgvector semantic search in PostgreSQL for lane economy, dispel/BKB interactions, and high-MMR itemization theory. Keyword search remains available when embeddings fail.
- **Three ways to use it.** A browser interface, a documented REST API, and a multi-turn terminal client (`bot.py`) share the same agent pipeline.

The checked-in Patch 7.42a offline fallback snapshot contains **127 heroes**, **181 build variants**, **166 item documents**, and **8 mechanics and patch guides** (**428 indexed documents** in total).

## Try it

Open the [live demo](https://ai-dota-chatbot.vercel.app/) and try:

| Ask | Explore |
| --- | --- |
| “What should I buy on Faceless Void?” | Multi-variant Immortal builds (`Battle Fury` vs `Mjollnir`) with visual item cards |
| “What if I'm playing against Axe, Silencer, and Phantom Assassin?” | Multi-turn follow-up draft adaptation & counter-itemization |
| “Pos 5 Abaddon build” | Role-locked support economy and realistic item timings |
| “What does Aghanim's Scepter do on Anti-Mage?” | Live Valve ability, Scepter/Shard, and numeric talent lookup |
| “What changed in Patch 7.42a and what replaced Khanda?” | Official live patch notes and removed/new item tracking |

Both the web chat and terminal client maintain rolling session history so follow-up questions remember your hero and role; click **Clear Memory** (or type `clear` in `bot.py`) to start a fresh draft context.

## How it works

```mermaid
flowchart LR
    UI["Web UI + Tier List / REST / CLI"] --> API["FastAPI"]
    API --> Agent["Gemini Tool-Calling Agent"]
    Agent --> Live["LiveDotaEngine (TTL Cache)"]
    Live --> Valve["Valve Datafeed (Auto-Patch, Heroes, Notes)"]
    Live --> STRATZ_Live["STRATZ GraphQL (Immortal Builds, Matchups, Tiers)"]
    Agent --> RAG["Hybrid Mechanics RAG + Stats Cache"]
    RAG --> DB[("Supabase PostgreSQL + pgvector")]
    STRATZ_Cron["Daily Cron (/api/cron)"] --> DB
    Data["Bundled JSON Snapshot"] --> Ingest["Bulk Ingestion"]
    Ingest --> DB
```

FastAPI serves the single-page web interface, `/chat`, and `/meta/tier-list` with zero frontend build step. During chat generation, Gemini invokes live tools backed by `LiveDotaEngine` (STRATZ Divine/Immortal role telemetry + official Valve patch feeds) alongside hybrid PostgreSQL mechanics retrieval and cached hero win rates. If external APIs are unreachable or unconfigured, `LiveDotaEngine` falls back cleanly to the bundled datasets in `app/data/`.

## Quick start

You need **Python 3.12+**, a **Supabase PostgreSQL database**, a **Google Gemini API key**, and a **STRATZ API token**. Run the commands below from the repository root.

### 1. Clone and install

```bash
git clone https://github.com/djzap47/ai-dota-chatbot.git
cd ai-dota-chatbot
python -m venv .venv
```

Activate the environment and copy the configuration template:

**Windows PowerShell**

```powershell
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
source .venv/bin/activate
cp .env.example .env
```

On systems where Python is named `python3`, use `python3 -m venv .venv` to create the environment.

```bash
python -m pip install -r requirements.txt
```

### 2. Configure your services

Edit `.env` using [.env.example](.env.example) as the reference:

| Variable | Purpose |
| --- | --- |
| `SUPABASE_DB_URL` | PostgreSQL connection URI. The template uses `postgresql+psycopg://` for psycopg 3. |
| `GOOGLE_API_KEY` | Gemini chat, tool-calling, and embedding requests. |
| `STRATZ_API_KEY` | Live Divine/Immortal role builds, matchups, meta tier lists, and daily stats sync. |
| `CRON_SECRET` | Shared secret for scraper and ingestion routes. **Set this before deploying.** |
| `GEMINI_MODEL` | Chat model; defaults to `gemini-3.5-flash-lite` in [config.py](app/config.py). Choose a model available to your API key. |
| `CHATBOT_TEMPERATURE` | Sampling temperature; defaults to `0.3`. |
| `EMBEDDING_MODEL` | Vector model; defaults to `gemini-embedding-2`. Use the same setting for ingestion and queries. |
| `CHAT_REQUESTS_PER_MINUTE` | Shared chat budget across all instances and visitors; defaults to `30`. |
| `CHAT_MAX_CONCURRENT` | Concurrent chat workers per process; defaults to `4`. |
| `UPSTREAM_TIMEOUT_SECONDS` | Timeout per Gemini request; defaults to `20` seconds. |

Keep `.env` local—Vercel reads its own project environment variables. Copy the transaction pooler connection string from your Supabase project and URL-encode special characters in the password. The application adds `sslmode=require` unless the URI already specifies an SSL mode.

### 3. Initialize and populate the database

Run [schema.sql](schema.sql) in the Supabase SQL Editor. It enables pgvector, creates `heroes`, `hero_stats`, `hero_documents`, and `chat_request_limits`, adds the vector index, and enables Row-Level Security on backend tables.

Then load the bundled Dota mechanics/fallback index and initial hero stats snapshot:

```bash
python scripts/bulk_ingest_all_dota_knowledge.py
python scripts/run_scraper.py
```

**The bulk loader validates local datasets and replaces `hero_documents` in one transaction.** If insertion fails, the previous index stays intact. Once initialized, live patch detection, role builds, abilities, matchups, and tier lists update automatically in memory without manual re-ingestion.

### 4. Start the app

```bash
python -m uvicorn api.index:app --reload --port 8000
```

- Web Pro-Tracker & Chat: [localhost:8000](http://localhost:8000/)
- Interactive API docs: [localhost:8000/docs](http://localhost:8000/docs)
- Database connectivity check: [localhost:8000/health](http://localhost:8000/health)

For terminal chat, run `python bot.py` in a separate terminal with the environment activated (`clear` resets conversation memory; `exit` quits).

## API at a glance

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Interactive web chat, visual build cards, and Immortal Meta Tier List |
| `GET` | `/api/info` | API metadata and available routes |
| `GET` | `/health` | Database connectivity status |
| `POST` | `/chat` | Multi-turn chat (`message` + optional `history`); returns `reply`, `status`, and optional visual `card` |
| `GET` | `/meta/tier-list?position=ALL&limit=12` | Live Divine/Immortal S/A/B meta tier list (`ALL`, `POSITION_1`..`POSITION_5`, or role names) |
| `GET` | `/heroes/top?limit=10` | Highest stored hero win rates on the latest sync date; limit 1–100 |
| `POST` | `/scraper/run` | Fetch and store daily STRATZ hero statistics |
| `GET` | `/api/cron` | Scheduled daily STRATZ statistics sync |
| `POST` | `/scraper/sync-meta` | Rebuild `hero_documents` from bundled `app/data/` datasets |

Maintenance routes (`/scraper/run`, `/api/cron`, `/scraper/sync-meta`) require `Authorization: Bearer <CRON_SECRET>`. Missing or blank `CRON_SECRET` disables them with HTTP 503; invalid tokens return HTTP 401.

Example multi-turn Python request:

```python
import requests

# Turn 1: Live Divine/Immortal build
r1 = requests.post(
    "http://localhost:8000/chat",
    json={"message": "What should I buy on Carry Faceless Void?"},
    timeout=60,
).json()
print(r1["reply"])

# Turn 2: Situational follow-up using conversation history
r2 = requests.post(
    "http://localhost:8000/chat",
    json={
        "message": "What if I'm playing against Axe, Silencer, and Phantom Assassin?",
        "history": [
            {"role": "user", "content": "What should I buy on Carry Faceless Void?"},
            {"role": "assistant", "content": r1["reply"]},
        ],
    },
    timeout=60,
).json()
print(r2["reply"])
```

Chat accepts up to 2,000 characters per message, up to 12 history turns, and a 16 KiB request body. The default deployment-wide budget is 30 requests per minute backed by PostgreSQL, with 4 concurrent generation workers per process. HTTP 429 indicates rate-limit, concurrency, or upstream quota exhaustion; HTTP 503 indicates an unavailable dependency.

## Upgrade an existing installation

1. Run [migrations/001_security.sql](migrations/001_security.sql) in the Supabase SQL Editor **before deploying** if upgrading an older schema. New installations already include these definitions in [schema.sql](schema.sql).
2. Install pinned dependencies with `python -m pip install -r requirements.txt`, verify `.env` against [.env.example](.env.example), and redeploy.
3. Optionally run `python scripts/bulk_ingest_all_dota_knowledge.py` locally if you change `EMBEDDING_MODEL` or update `app/data/game_mechanics.json`.

## Deploy to Vercel

1. Import the repository into Vercel with the repository root as the project directory.
2. Add the environment variables from `.env.example`, including `SUPABASE_DB_URL`, `GOOGLE_API_KEY`, `STRATZ_API_KEY`, and a strong random `CRON_SECRET`.
3. Initialize Supabase using the quick-start steps above.
4. Deploy with the included [vercel.json](vercel.json), then verify `/`, `/docs`, `/meta/tier-list`, and `/health`.

Vercel routes requests to `api/index.py` and runs `/api/cron` daily at `00:00 UTC` (`0 0 * * *`) to refresh stored `hero_stats`.

## Working on the project

```bash
python -m unittest discover -s tests -v
python -m compileall -q api app scripts bot.py
git diff --check
```

Offline regression and security tests use local datasets and mocked services, requiring no API keys or network access. GitHub Actions runs them on Python 3.12 and 3.14, audits `requirements.txt` with `pip-audit`, and runs PostgreSQL/pgvector integration tests (`TEST_DATABASE_URL` pointing to `dota_test`).

For dependency updates, edit `requirements.in`, compile `requirements.txt` with `uv`, reinstall, and run the checks above:

```bash
uv pip compile requirements.in --universal --python-version 3.12 --upgrade --output-file requirements.txt
python -m pip install -r requirements.txt
python -m pip check
```

See [docs/data-maintenance.md](docs/data-maintenance.md) for details on live caching vs. offline snapshot maintenance.

## Current limits

- Live builds, matchups, and tier lists use TTL caches in `LiveDotaEngine` (30-minute patch checks; 2-hour STRATZ role/build/matchup caches) and fall back to the checked-in `app/data/` snapshot when `STRATZ_API_KEY` or upstream network access is unavailable.
- Multi-turn conversation memory is session-scoped in the client (`history` payload) rather than persisted in user accounts. There is no Steam login or personal match-history dashboard.
- Generated answers combine live statistics and ability mechanics with LLM reasoning and are not a gameplay guarantee.
- The public chat endpoint shares a deployment-wide request budget across visitors; configure provider billing caps separately.
- `/health` checks PostgreSQL connectivity only; it does not probe Gemini or STRATZ.

## Credits and license

Game constants and icons come from Valve's Dota 2 data feed, Steam CDN, and [OpenDota's dotaconstants](https://github.com/odota/dotaconstants). Divine/Immortal telemetry comes from [STRATZ](https://stratz.com/).

Project code is available under the [MIT license](LICENSE). Dota 2 is a registered trademark of Valve Corporation. This is an independent community project; third-party game data and assets remain subject to their respective terms.
