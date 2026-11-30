"""Offline regression checks: no API keys, network calls, or live database."""

import contextlib
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy.pool import NullPool

# Override any local .env credentials before importing application settings.
with patch.dict(os.environ, {
    "SUPABASE_DB_URL": "",
    "GOOGLE_API_KEY": "",
    "STRATZ_API_KEY": "",
    "CRON_SECRET": "",
}):
    from api import index
    from app import database
    from app.config import Settings
    from app.services import api_cache
    from app.services.live_dota import live_engine
    from app.services.rag import extract_keywords
    from scripts.bulk_ingest_all_dota_knowledge import build_all_knowledge_chunks


ROOT = Path(__file__).resolve().parents[1]


class ConfigurationTests(unittest.TestCase):
    def test_database_url_normalization_and_ssl(self):
        cases = [
            ("", ""),
            ("postgres://user:pass@localhost/db",
             "postgresql://user:pass@localhost/db?sslmode=require"),
            ("postgresql+psycopg://user:pass@localhost/db?connect_timeout=5",
             "postgresql+psycopg://user:pass@localhost/db?connect_timeout=5&sslmode=require"),
            ("postgresql://user:pass@localhost/db?sslmode=verify-full",
             "postgresql://user:pass@localhost/db?sslmode=verify-full"),
        ]
        with patch.dict(os.environ, {}, clear=True):
            for original, expected in cases:
                with self.subTest(uri=original):
                    config = Settings(_env_file=None, SUPABASE_DB_URL=original)
                    self.assertEqual(config.sqlalchemy_db_url, expected)

    def test_driver_options_match_the_selected_postgres_driver(self):
        # Intercept the DBAPI call itself: exercise the real engine without a socket.
        for scheme in ("postgresql", "postgresql+psycopg", "postgresql+psycopg2"):
            with self.subTest(scheme=scheme), contextlib.ExitStack() as stack:
                stack.enter_context(patch.object(database, "_engine", None))
                stack.enter_context(patch.object(database, "_SessionLocal", None))
                stack.enter_context(patch.object(
                    database.settings, "SUPABASE_DB_URL",
                    f"{scheme}://test:test@localhost/test",
                ))
                engine = database.get_engine()
                stack.callback(engine.dispose)
                self.assertIsInstance(engine.pool, NullPool)
                self.assertIs(database.get_engine(), engine)
                with patch.object(
                    engine.dialect.loaded_dbapi, "connect",
                    side_effect=RuntimeError("connection intercepted"),
                ) as connect:
                    with self.assertRaisesRegex(RuntimeError, "connection intercepted"):
                        engine.raw_connection()
                options = connect.call_args.kwargs
                self.assertEqual(options["sslmode"], "require")
                if engine.dialect.driver == "psycopg":
                    self.assertIn("prepare_threshold", options)
                    self.assertIsNone(options["prepare_threshold"])
                else:
                    self.assertNotIn("prepare_threshold", options)

    def test_missing_database_url_fails_before_connecting(self):
        with patch.object(database, "_engine", None), patch.object(
            database.settings, "SUPABASE_DB_URL", ""
        ):
            with self.assertRaisesRegex(ValueError, "SUPABASE_DB_URL"):
                database.get_engine()


class ApiTests(unittest.TestCase):
    def setUp(self):
        budget_patch = patch.object(index, "consume_chat_budget")
        budget_patch.start()
        self.addCleanup(budget_patch.stop)
        self.client = TestClient(index.app)
        self.addCleanup(self.client.close)
        secret_patch = patch.object(index.settings, "CRON_SECRET", "test-secret")
        secret_patch.start()
        self.addCleanup(secret_patch.stop)

    def test_home_serves_the_chat_interface(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn('id="chatForm"', response.text)

    def test_openapi_exposes_the_documented_routes(self):
        response = self.client.get("/openapi.json")
        self.assertEqual(response.status_code, 200)
        paths = response.json()["paths"]
        for route in ("/", "/api/info", "/health", "/chat", "/meta/tier-list",
                      "/heroes/catalog", "/draft/recommend", "/heroes/top",
                      "/api/cron", "/scraper/run", "/scraper/sync-meta"):
            self.assertIn(route, paths)

    def test_blank_chat_does_not_call_the_model(self):
        with patch.object(index, "get_chat_response", new_callable=AsyncMock) as chat:
            response = self.client.post("/chat", json={"message": "  \n "})
        self.assertEqual(response.status_code, 400)
        chat.assert_not_awaited()

    def test_missing_chat_message_is_rejected(self):
        response = self.client.post("/chat", json={})
        self.assertEqual(response.status_code, 422)

    def test_chat_returns_the_service_reply(self):
        with patch.object(index, "get_chat_response", new_callable=AsyncMock,
                          return_value="Example reply") as chat:
            response = self.client.post("/chat", json={"message": "Pudge build?"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"reply": "Example reply", "status": "success"})
        chat.assert_awaited_once_with("Pudge build?")

    def test_chat_forwards_multi_turn_history_when_provided(self):
        history = [{"role": "user", "content": "What should I buy on Faceless Void?"},
                   {"role": "assistant", "content": "Power Treads, Maelstrom, Manta Style, Black King Bar"}]
        with patch.object(index, "get_chat_response", new_callable=AsyncMock,
                          return_value="Add Monkey King Bar vs PA.") as chat:
            response = self.client.post("/chat", json={
                "message": "What if they have Phantom Assassin?",
                "history": history,
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"], "Add Monkey King Bar vs PA.")
        chat.assert_awaited_once_with("What if they have Phantom Assassin?", history)

    def test_meta_tier_list_endpoint_returns_patch_and_heroes(self):
        sample = {"patch": "7.42a", "position": "Pos 1 Carry", "heroes": [{"hero_id": 41, "hero_name": "Faceless Void", "win_rate": 53.2, "matches": 1800, "tier": "S"}]}
        with patch.object(live_engine, "fetch_immortal_tier_list", return_value=sample) as tier_mock:
            response = self.client.get("/meta/tier-list?position=POSITION_1&limit=5")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), sample)
        tier_mock.assert_called_once_with("POSITION_1", 5)

    def test_heroes_catalog_and_draft_recommend_endpoints(self):
        cat_resp = self.client.get("/heroes/catalog")
        self.assertEqual(cat_resp.status_code, 200)
        self.assertGreaterEqual(len(cat_resp.json()), 120)

        fake_draft = {"card_type": "draft_recommendations", "patch": "7.42a", "role": "Pos 1 Carry", "recommendations": [{"rank": 1, "hero_name": "Sven"}]}
        with patch.object(live_engine, "recommend_last_pick", return_value=fake_draft) as rec_mock:
            d_resp = self.client.post("/draft/recommend", json={"role": "POSITION_1", "allies": ["Magnus"], "enemies": ["Phantom Lancer"]})
        self.assertEqual(d_resp.status_code, 200)
        self.assertEqual(d_resp.json(), fake_draft)
        rec_mock.assert_called_once_with("POSITION_1", ["Magnus"], ["Phantom Lancer"], 5)

    def test_chat_service_exception_returns_500(self):
        with patch.object(index, "get_chat_response", new_callable=AsyncMock,
                          side_effect=RuntimeError("service unavailable")):
            response = self.client.post("/chat", json={"message": "Pudge build?"})
        self.assertEqual(response.status_code, 500)

    def test_health_checks_and_closes_the_database_session(self):
        session = MagicMock()
        with patch.object(index, "SessionLocal", return_value=session):
            response = self.client.get("/health")
        self.assertEqual(response.json()["status"], "healthy")
        session.execute.assert_called_once()
        session.close.assert_called_once()

    def test_health_reports_degraded_and_closes_on_query_failure(self):
        session = MagicMock()
        session.execute.side_effect = RuntimeError("database unavailable")
        with patch.object(index, "SessionLocal", return_value=session):
            response = self.client.get("/health")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "degraded")
        session.close.assert_called_once()

    def test_scraper_routes_reject_missing_or_wrong_secrets(self):
        with patch.object(index, "run_scraper_task") as scraper, patch(
            "scripts.bulk_ingest_all_dota_knowledge.bulk_ingest_into_supabase"
        ) as ingest:
            for method, route in (("GET", "/api/cron"), ("POST", "/scraper/run"),
                                  ("POST", "/scraper/sync-meta")):
                for headers in ({}, {"Authorization": "Bearer incorrect"}):
                    with self.subTest(route=route, headers=headers):
                        response = self.client.request(method, route, headers=headers)
                        self.assertEqual(response.status_code, 401)
        scraper.assert_not_called()
        ingest.assert_not_called()

    def test_authorized_stats_sync_invalidates_the_chat_cache(self):
        for method, route in (("GET", "/api/cron"), ("POST", "/scraper/run")):
            with self.subTest(route=route), patch.object(
                index, "run_scraper_task", return_value=127
            ) as scraper, patch.object(index, "invalidate_stats_cache") as invalidate:
                response = self.client.request(
                    method, route, headers={"Authorization": "Bearer test-secret"}
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["updated_count"], 127)
                scraper.assert_called_once()
                invalidate.assert_called_once()

    def test_authorized_knowledge_sync_returns_the_ingestion_count(self):
        with patch("scripts.bulk_ingest_all_dota_knowledge.bulk_ingest_into_supabase",
                   return_value=450) as ingest:
            response = self.client.post(
                "/scraper/sync-meta", headers={"Authorization": "Bearer test-secret"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["updated_count"], 450)
        ingest.assert_called_once()


class KnowledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.datasets = {
            path.stem: json.loads(path.read_text(encoding="utf-8"))
            for path in (ROOT / "app" / "data").glob("*.json")
        }
        with contextlib.redirect_stdout(io.StringIO()):
            cls.chunks = build_all_knowledge_chunks()

    def test_builds_and_matchups_cover_the_bundled_heroes(self):
        hero_ids = set(self.datasets["heroes"])
        self.assertEqual(set(self.datasets["hero_builds"]), hero_ids)
        self.assertEqual(set(self.datasets["hero_matchups"]), hero_ids)

    def test_every_build_has_four_nonempty_game_phases(self):
        for hero_id, entry in self.datasets["hero_builds"].items():
            with self.subTest(hero=hero_id):
                self.assertTrue(entry["builds"])
                for build in entry["builds"]:
                    for phase in ("starting", "early", "mid", "late"):
                        self.assertIsInstance(build[phase], str)
                        self.assertTrue(build[phase].strip())

    def test_chunks_are_nonempty_and_have_unique_titles(self):
        titles = [title for _, title, _ in self.chunks]
        self.assertEqual(len(titles), len(set(titles)))
        for chunk in self.chunks:
            self.assertTrue(all(isinstance(value, str) and value.strip() for value in chunk))

    def test_ingestion_preserves_each_hero_build_variant(self):
        by_title = {title: content for _, title, content in self.chunks}
        for entry in self.datasets["hero_builds"].values():
            title = f"{entry['hero_name']} - High-MMR Item Build & Matchups"
            with self.subTest(hero=entry["hero_name"]):
                content = by_title[title]
                for build in entry["builds"]:
                    for phase in ("starting", "early", "mid", "late"):
                        self.assertIn(build[phase], content)

    def test_chunks_are_free_of_raw_template_tokens_and_removed_items(self):
        removed = ("Khanda", "Helm of the Overlord", "Javelin")
        for category, title, content in self.chunks:
            with self.subTest(title=title):
                self.assertNotIn("{s:", content)
                self.assertNotIn("CD: [", content)
                self.assertNotIn("Mana: [", content)
                self.assertNotIn("Situational meta items", content)
                if not category.startswith("Patch"):
                    for obs in removed:
                        self.assertNotIn(obs, title)
        for entry in self.datasets["hero_builds"].values():
            for build in entry["builds"]:
                joined = " | ".join(build[p] for p in ("starting", "early", "mid", "late"))
                for obs in removed:
                    self.assertNotIn(obs, joined)
                self.assertNotIn("Bottle", build["starting"])

    def test_keyword_extraction_handles_aliases_io_and_patch_numbers(self):
        self.assertIn("io", extract_keywords("What should I buy on Io?"))
        self.assertIn("queen", extract_keywords("qop build"))
        self.assertIn("anti-mage", extract_keywords("What are Anti-Mage's talents?"))
        self.assertIn("pudge", extract_keywords("Pudge's win rate"))
        self.assertIn("7.42a", extract_keywords("What changed in 7.42a?"))
        self.assertIn("black", extract_keywords("bkb cost"))

    def test_live_engine_resolves_aliases_removed_items_and_draft_counters(self):
        with patch.object(live_engine, "ensure_fresh_patch", return_value="7.42a"), patch.object(
            live_engine, "fetch_live_matchups_by_id", return_value={"strong_against": [], "counters": [], "vs_map": {"Silencer": 48.5}}
        ):
            self.assertEqual(live_engine.resolve_hero("qop")["localized_name"], "Queen of Pain")
            self.assertEqual(live_engine.resolve_hero("wisp")["localized_name"], "Io")
            khanda = live_engine.fetch_live_item_details("Khanda")
            self.assertEqual(khanda["status"], "REMOVED")
            self.assertIn("Caduceus", khanda["note"])
            counters = live_engine.compute_counter_itemization(41, "POSITION_1", ["Silencer", "Phantom Assassin"])
            self.assertEqual(len(counters), 2)
            silencer_items = {it["name"] for it in counters[0]["recommended_items"]}
            pa_items = {it["name"] for it in counters[1]["recommended_items"]}
            self.assertTrue(silencer_items & {"Manta Style", "Black King Bar", "Satanic"})
            self.assertTrue(pa_items & {"Monkey King Bar", "Bloodthorn", "Silver Edge"})

    def test_tier_list_clips_pre_patch_days_and_keeps_tiers_monotonic(self):
        fake_hs = {
            "p1": [
                # Older day spike (56% WR) — excluded by fresh 48-60h window so falling heroes don't coast!
                {"heroId": 44, "day": 1795400000, "matchCount": 19000, "winCount": 11000},
                {"heroId": 42, "day": 1795564800, "matchCount": 1000, "winCount": 560},
                # Latest completed UTC day
                {"heroId": 44, "day": 1795651200, "matchCount": 1200, "winCount": 580},
                {"heroId": 42, "day": 1795651200, "matchCount": 1000, "winCount": 520},
                {"heroId": 18, "day": 1795651200, "matchCount": 4000, "winCount": 2035},
                {"heroId": 41, "day": 1795651200, "matchCount": 1500, "winCount": 815},
            ],
            "h1": [
                # Live recent hours after latest completed day (1795651200 + 86400 = 1795737600)
                {"heroId": 42, "hour": 1795741200, "matchCount": 1000, "winCount": 490},
            ],
            "p2": [], "p3": [], "p4": [], "p5": [],
            "h2": [], "h3": [], "h4": [], "h5": [],
        }
        with patch.object(live_engine, "ensure_fresh_patch", return_value="7.42a"), patch.object(
            live_engine, "active_patch_timestamp", 1795507200
        ), patch.object(live_engine, "_role_dist_cache", (0.0, {})), patch.object(
            live_engine, "_stratz_post", return_value={"heroStats": fake_hs}
        ):
            tier_data = live_engine.fetch_immortal_tier_list("POSITION_1", limit=10)
            by_name = {h["hero_name"]: h for h in tier_data["heroes"]}
            self.assertEqual(by_name["Phantom Assassin"]["matches"], 1200)
            # Wraith King averages latest completed day (520/1000) + live hours (490/1000) = 1010/2000 = 50.5% (excluding old 56% spike!)
            self.assertEqual(by_name["Wraith King"]["matches"], 2000)
            self.assertEqual(by_name["Wraith King"]["win_rate"], 50.5)
            tier_order = {"S": 0, "A": 1, "B": 2}
            ranks = [tier_order[h["tier"]] for h in tier_data["heroes"]]
            self.assertEqual(ranks, sorted(ranks))

    def test_api_cache_is_safe_noop_when_database_unconfigured(self):
        with patch.object(api_cache.settings, "SUPABASE_DB_URL", ""), patch.object(api_cache, "SessionLocal") as sl:
            self.assertIsNone(api_cache.get_cached_payload("any_key"))
            api_cache.set_cached_payload("any_key", {"ok": True}, 60)
            api_cache.purge_expired_or_prefix("any")
        sl.assert_not_called()

    def test_skill_order_talents_and_neutral_tiers_attached_to_builds(self):
        with patch.object(live_engine, "ensure_fresh_patch", return_value="7.42a"), patch.object(
            live_engine, "get_all_role_distributions", return_value={}
        ), patch.object(
            live_engine, "get_active_neutral_tiers", return_value={"1": ["possessed_mask", "chipped_vest"], "2": ["imp_claw", "mana_draught"], "3": ["serrated_shiv", "ceremonial_robe"], "4": ["mind_breaker", "minotaur_horn"], "5": ["stygian_desolator", "pirate_hat"]}
        ), patch.object(live_engine, "_build_cache", {}):
            bld = live_engine.fetch_live_hero_build("Faceless Void", role="pos 1")
            v0 = bld["variants"][0]
            self.assertEqual(len(v0["skill_build"]["max_order"]), 3)
            self.assertEqual(len(v0["skill_build"]["first_6_levels"]), 6)
            self.assertEqual(len(v0["talents"]), 4)
            self.assertEqual(set(v0["neutral_items"].keys()), {"1", "2", "3", "4", "5"})

    def test_recommend_last_pick_ranks_candidates_and_excludes_picked(self):
        fake_dists = {
            97: [{"position": "POSITION_3", "label": "Pos 3 Offlane", "matches": 2000, "wins": 1020, "win_rate": 51.0, "pick_share": 80.0}],
            12: [{"position": "POSITION_1", "label": "Pos 1 Carry", "matches": 3000, "wins": 1500, "win_rate": 50.0, "pick_share": 90.0}],
            18: [{"position": "POSITION_1", "label": "Pos 1 Carry", "matches": 4000, "wins": 2120, "win_rate": 53.0, "pick_share": 92.0}],
            44: [{"position": "POSITION_1", "label": "Pos 1 Carry", "matches": 3000, "wins": 1440, "win_rate": 48.0, "pick_share": 95.0}],
        }
        # PL (12) loses badly to Sven (18) (12 only wins 380/1000 vs 18 => Sven has 62% WR vs PL!)
        fake_dryads = {
            12: {"vs": {18: (1000, 380), 44: (1000, 540)}, "with": {}},
            97: {"vs": {}, "with": {18: (1000, 560), 44: (1000, 480)}},
        }
        with patch.object(live_engine, "ensure_fresh_patch", return_value="7.42a"), patch.object(
            live_engine, "get_all_role_distributions", return_value=fake_dists
        ), patch.object(live_engine, "fetch_hero_dryads", return_value=fake_dryads):
            res = live_engine.recommend_last_pick("Pos 1", ally_heroes=["Magnus"], enemy_heroes=["Phantom Lancer"], top_n=5)
            self.assertEqual(res["card_type"], "draft_recommendations")
            rec_names = [r["hero_name"] for r in res["recommendations"]]
            self.assertEqual(rec_names[0], "Sven")
            self.assertNotIn("Magnus", rec_names)
            self.assertNotIn("Phantom Lancer", rec_names)

    def test_analyze_match_parses_match_and_steam_ids_and_benchmarks(self):
        fake_match = {
            "match_id": 9111239590,
            "duration": 2100,
            "radiant_win": True,
            "players": [
                {
                    "account_id": 12345678,
                    "personaname": "Tester",
                    "player_slot": 0,
                    "hero_id": 41,
                    "lane_role": 1,
                    "kills": 9, "deaths": 3, "assists": 11,
                    "gold_per_min": 650, "xp_per_min": 780, "net_worth": 22500,
                    "hero_damage": 28000, "tower_damage": 6200, "last_hits": 290, "denies": 14,
                    "lh_t": [0, 3, 7, 12, 18, 25, 31, 37, 44, 51, 58],
                    "purchase_log": [{"time": 840, "key": "bfury"}, {"time": 1320, "key": "manta"}],
                    "item_0": 63, "item_1": 145, "item_2": 147, "item_3": 0, "item_4": 0, "item_5": 0,
                    "item_neutral": 0,
                },
                {"account_id": 999, "player_slot": 128, "hero_id": 75, "gold_per_min": 400},
            ],
        }
        recent_resp = MagicMock(status_code=200)
        recent_resp.json.return_value = [{"match_id": 9111239590, "hero_id": 41}]
        with patch.object(live_engine, "ensure_fresh_patch", return_value="7.42a"), patch.object(
            live_engine, "_fetch_opendota_match", return_value=fake_match
        ), patch.object(
            live_engine, "fetch_live_hero_build",
            return_value={
                "variants": [{"phases_rich": {"mid": [{"key": "bfury", "min": 14}, {"key": "manta", "min": 21}]}}],
                "counter_adaptations": [{"enemy_name": "Silencer", "threats": ["Global Silence"], "recommended_items": [{"key": "black_king_bar", "name": "Black King Bar"}]}],
            },
        ), patch("app.services.live_dota.requests.get", return_value=recent_resp):
            rep1 = live_engine.analyze_match("9111239590", hero_hint="Faceless Void")
            self.assertEqual(rep1["card_type"], "match_analysis")
            self.assertEqual(rep1["result"], "Victory")
            self.assertEqual(rep1["stats"]["lh10"], 58)
            self.assertEqual(rep1["item_timings"][0]["bought_min"], 14)
            self.assertTrue(any("Black King Bar" in pt for pt in rep1["coaching_points"]))

            # 64-bit Steam ID converts cleanly to account_id 12345678
            rep2 = live_engine.analyze_match(str(76561197960265728 + 12345678))
            self.assertEqual(rep2["match_id"], 9111239590)
            self.assertEqual(rep2["hero_name"], "Faceless Void")


if __name__ == "__main__":
    unittest.main()
