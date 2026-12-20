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
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white" alt="Docker Compose">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-e3b675" alt="MIT license"></a>
</p>

## What it does

- **Zero-touch live Immortal builds & auto-patch detection.** `LiveDotaEngine` (`app/services/live_dota.py`) polls Valve's official patch feed every 30 minutes, hot-reloads hero/item catalogs when new patches release, and clusters real-time STRATZ Divine/Immortal role-specific item paths (Positions 1–5) with purchase minute timings and automatic multi-build splits (e.g. `Battle Fury` vs `Mjollnir`).
- **Complete build cards: Skill Orders, Talents & Tier 1–5 Neutrals.** Every hero build card includes live Divine/Immortal ability max priority, Level 1–6 leveling order with Valve icons, Level 10–25 Talent pick & win rates, and role-scored Tier 1–5 Neutral artifacts.
- **Interactive 5v5 Draft Picker & Last-Pick Recommender.** Pick up to 4 allies, 5 enemies, and your role (`Pos 1`–`Pos 5`) in the collapsible Draft Bar (or ask in chat) to rank the Top 5 last-pick heroes using live STRATZ `with` synergy + `vs` counter matrices and draft mechanics.
- **Personal Match ID & Steam Friend ID Post-Game Coach.** Paste any Match ID or Steam Friend ID (e.g. `"Analyze match 9111239590"`) to compare GPM, XPM, 10-minute CS, item purchase timings, and enemy counter-items directly against Immortal benchmarks on a visual Post-Game Report Card.
- **Multi-turn memory & Supabase serverless L2 cache.** Follow-up questions retain conversation context across turns, while `live_api_cache` in PostgreSQL caches STRATZ/Valve/OpenDota payloads across serverless cold starts.
- **Hybrid Dota mechanics retrieval & Pro-Tracker Web UI.** Combines keyword search with 768-dimensional pgvector retrieval alongside a live pure-Immortal Ranked (`~48–60h`) Position 1–5 Meta Tier List sidebar, REST API, and CLI (`bot.py`).

The checked-in Patch 7.42a offline fallback snapshot contains **127 heroes**, **181 build variants**, **166 item documents**, and **8 mechanics and patch guides** (**428 indexed documents** in total).

## Try it

Open the [live demo](https://ai-dota-chatbot.vercel.app/) and try:

| Ask | Explore |
| --- | --- |
| “What should I buy on Faceless Void?” | Multi-variant Immortal builds, Skill Order, Talents & Neutrals |
| “What if I'm playing against Axe, Silencer, and Phantom Assassin?” | Multi-turn follow-up draft adaptation & counter-itemization |
| “Who should I last-pick Pos 1 with Magnus and Lion vs PL, Puck, and Timber?” | Live 5v5 synergy & counter Last-Pick Recommender |
| “Analyze match 9111239590” | Post-Game Coaching Report vs Immortal timings & GPM/XPM |
| “Pos 5 Abaddon build” | Role-locked support economy, skills, and neutral artifacts |

Both the web chat and terminal client maintain rolling session history so follow-up questions remember your hero and role; click **Clear Memory** (or type `clear` in `bot.py`) to start a fresh draft context.

## How it works

```mermaid
flowchart LR
    UI["Web UI + 5v5 Draft Picker + Tier List / REST / CLI"] --> API["FastAPI"]
    API --> Agent["Gemini Tool-Calling Agent (8 Live Tools)"]
    API --> Draft["Direct Draft & Tier Endpoints"]
    Agent --> Live["LiveDotaEngine (L1 + Supabase L2 Cache)"]
    Draft --> Live
    Live --> Valve["Valve Datafeed (Auto-Patch, Heroes, Neutrals)"]
    Live --> STRATZ_Live["STRATZ GraphQL (Immortal Ranked Builds, Talents, Matchups)"]
    Live --> OpenDota["OpenDota API (Match & Player Replay Analysis)"]
    Live <--> DB[("Supabase PostgreSQL + pgvector")]
    Agent --> RAG["Hybrid Mechanics RAG + Stats Cache"]
    RAG --> DB
    STRATZ_Cron["Daily Cron (/api/cron)"] --> DB
```

FastAPI serves the single-page web interface, `/chat`, `/draft/recommend`, `/heroes/catalog`, and `/meta/tier-list` with zero frontend build step. During chat generation, Gemini invokes live tools backed by `LiveDotaEngine` (STRATZ Immortal telemetry, official Valve feeds, and OpenDota match logs, backed by L1 memory + `live_api_cache` in Supabase) alongside hybrid PostgreSQL mechanics retrieval. If external APIs are unreachable or unconfigured, `LiveDotaEngine` falls back cleanly to the bundled datasets in `app/data/`.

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

Run [schema.sql](schema.sql) in the Supabase SQL Editor. It enables pgvector, creates `heroes`, `hero_stats`, `hero_documents`, `chat_request_limits`, and `live_api_cache`, adds the HNSW vector index, and enables Row-Level Security on all backend tables.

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

## Run with Docker

You can run the full **FastAPI + PostgreSQL (`pgvector`)** stack locally with [Dockerfile](Dockerfile) and [docker-compose.yml](docker-compose.yml) without setting up an external Supabase project:

```bash
cp .env.example .env   # add GOOGLE_API_KEY and STRATZ_API_KEY
docker compose up --build
```

On first boot, the `db` service (`pgvector/pgvector:pg16`) automatically initializes [schema.sql](schema.sql) and persists data in the `pgdata` volume while `web` runs as a non-root user with a built-in `/health` check. Once running, visit [localhost:8000](http://localhost:8000/) or run one-off tasks inside the container:

```bash
# Populate local pgvector knowledge index and Immortal stats
docker compose run --rm web python scripts/bulk_ingest_all_dota_knowledge.py
docker compose run --rm web python scripts/run_scraper.py

# Run the terminal chatbot inside the container
docker compose run --rm -it web python bot.py

# Stop and remove containers (add -v to reset the local database volume)
docker compose down
```

To run only the application container against your existing Supabase database instead of the local `db` container:

```bash
docker build -t ai-dota-tracker .
docker run --rm -p 8000:8000 --env-file .env ai-dota-tracker
```

## API at a glance

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Interactive web chat, visual build cards, and Immortal Meta Tier List |
| `GET` | `/api/info` | API metadata and available routes |
| `GET` | `/health` | Database connectivity status |
| `POST` | `/chat` | Multi-turn chat (`message` + optional `history`); returns `reply`, `status`, and optional visual `card` (`hero_build`, `draft_recommendations`, `match_analysis`) |
| `GET` | `/heroes/catalog` | Hero list (`id`, `name`, `icon`) for the 5v5 Draft Picker |
| `POST` | `/draft/recommend` | Rank Top 5 last-pick heroes for `role`, `allies`, and `enemies` |
| `GET` | `/meta/tier-list?position=ALL&limit=12` | Live pure-Immortal Ranked S/A/B meta tier list (`ALL`, `POSITION_1`..`POSITION_5`, or role names) |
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

1. Run [migrations/001_security.sql](migrations/001_security.sql) and [migrations/002_live_api_cache.sql](migrations/002_live_api_cache.sql) in the Supabase SQL Editor **before deploying** if upgrading an older schema. New installations already include these definitions in [schema.sql](schema.sql).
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

Offline regression and security tests use local datasets and mocked services, requiring no API keys or network access. GitHub Actions runs them on Python 3.12 and 3.14, audits `requirements.txt` with `pip-audit`, runs PostgreSQL/pgvector integration tests (`TEST_DATABASE_URL` pointing to `dota_test`), and verifies the Docker Compose build and container health checks.

For dependency updates, edit `requirements.in`, compile `requirements.txt` with `uv`, reinstall, and run the checks above:

```bash
uv pip compile requirements.in --universal --python-version 3.12 --upgrade --output-file requirements.txt
python -m pip install -r requirements.txt
python -m pip check
```

See [docs/data-maintenance.md](docs/data-maintenance.md) for details on live caching vs. offline snapshot maintenance.

## Current limits

- `LiveDotaEngine` uses two-level TTL caching (L1 memory + `live_api_cache` JSONB in Supabase): 30-minute patch checks, 30-minute pure-Immortal Ranked (`~48–60h` `winDay` + `winHour`) role/tier distributions, and 2-hour build/matchup caches, falling back to `app/data/` when upstream APIs are unavailable.
- Match ID and Steam Friend ID post-game coaching reads public match data from OpenDota (with STRATZ fallback); looking up recent games by Steam Friend ID requires `"Expose Public Match Data"` enabled in Dota 2. Multi-turn chat memory is session-scoped (`history` payload) with no Steam OAuth login.
- Generated answers combine live statistics and ability mechanics with LLM reasoning and are not a gameplay guarantee.
- The public chat endpoint shares a deployment-wide request budget across visitors; configure provider billing caps separately.
- `/health` checks PostgreSQL connectivity only; it does not probe Gemini, STRATZ, or OpenDota.

## Credits and license

Game constants and icons come from Valve's Dota 2 data feed, Steam CDN, and [OpenDota's dotaconstants](https://github.com/odota/dotaconstants). Live Immortal telemetry comes from [STRATZ](https://stratz.com/), and public match/replay lookups use [OpenDota](https://www.opendota.com/).

Project code is available under the [MIT license](LICENSE). Dota 2 is a registered trademark of Valve Corporation. This is an independent community project; third-party game data and assets remain subject to their respective terms.
