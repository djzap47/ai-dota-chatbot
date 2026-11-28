import asyncio
import contextvars
import json
import logging
import time
from threading import BoundedSemaphore
from typing import Optional, List, Dict, Any

from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI

from app.config import settings
from app.database import SessionLocal
from app.models import HeroStat
from app.services.errors import ServiceError

logger = logging.getLogger(__name__)
_chat_slots = BoundedSemaphore(settings.CHAT_MAX_CONCURRENT)

# Per-request mutable container for visual build cards (safe across concurrent async tasks & worker threads)
_card_box: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar("chat_card_box", default=None)


def reset_card_box() -> Dict[str, Any]:
    box: Dict[str, Any] = {"card": None}
    _card_box.set(box)
    return box


# In-memory cache for the 127 hero stats (cached for 10 minutes to minimize DB queries)
_stats_cache: Optional[str] = None
_stats_cache_time: float = 0.0


def get_hero_stats_summary() -> str:
    """
    Fetch and cache the latest Immortal bracket hero statistics as formatted text.
    All 127 heroes fit into ~900 tokens, enabling instant single-round LLM responses.
    """
    global _stats_cache, _stats_cache_time
    now = time.time()

    if _stats_cache and (now - _stats_cache_time < 600):
        return _stats_cache

    try:
        db = SessionLocal()
        try:
            stats = db.query(HeroStat).order_by(HeroStat.win_rate.desc()).all()
            if stats:
                formatted_items = [
                    f"{s.hero_name}: {s.win_rate}% WR ({s.match_count:,} matches)"
                    for s in stats if s.hero_name
                ]
                _stats_cache = " | ".join(formatted_items)
                _stats_cache_time = now
                return _stats_cache
        finally:
            db.close()
    except Exception as e:
        logger.warning("Statistics lookup failed (%s)", type(e).__name__)
        if _stats_cache:
            return _stats_cache

    return "No database statistics available yet. Run scraper to populate."


def invalidate_stats_cache():
    """Call after scraper run to force refresh on next request."""
    global _stats_cache, _stats_cache_time
    _stats_cache = None
    _stats_cache_time = 0.0


# =====================================================================
# LIVE AGENT TOOLS (AUTO-SYNCED STRATZ IMMORTAL + OFFICIAL VALVE FEED)
# =====================================================================

@tool
def get_live_hero_build(
    hero_name: str,
    role: str = "",
    enemy_heroes: Optional[List[str]] = None,
) -> str:
    """
    Fetch real-time Divine/Immortal role-specific item builds, purchase minute timings,
    build path clusters (e.g. Mjollnir vs Battle Fury), and situational counter-items
    against enemy_heroes for any Dota 2 hero on the current patch.
    Always call this tool whenever the user asks what items to buy/build on a hero or how to itemize against enemies.
    """
    from app.services.live_dota import live_engine
    data = live_engine.fetch_live_hero_build(hero_name, role=role or None, enemy_heroes=enemy_heroes or None)
    if "error" in data:
        return data["error"]

    box = _card_box.get()
    if isinstance(box, dict):
        box["card"] = {
            "hero_name": data["hero_name"],
            "hero_icon": data["hero_icon"],
            "patch": data["patch"],
            "win_rate": data.get("win_rate"),
            "matches": data.get("matches"),
            "variants": [
                {
                    "name": v["name"],
                    "win_rate": v.get("win_rate"),
                    "pick_share": v.get("pick_share"),
                    "phases": v["phases_rich"],
                }
                for v in data["variants"]
            ],
            "counter_adaptations": data.get("counter_adaptations") or [],
        }

    lines = [
        f"LIVE DIVINE/IMMORTAL BUILD DATA — {data['hero_name']} (Patch {data['patch']})"
        + (f" | Overall Immortal WR: {data['win_rate']}% ({data['matches']:,} matches)" if data.get("win_rate") else "")
    ]
    for idx, v in enumerate(data["variants"], 1):
        stats_tag = ""
        if v.get("pick_share") and v.get("win_rate"):
            stats_tag = f" [{v['pick_share']}% pick share, {v['win_rate']}% WR]"
        lines.append(
            f"\nBuild {idx} ({v['name']}){stats_tag}:\n"
            f"• Starting Items: {v['starting']}\n"
            f"• Early Game: {v['early']}\n"
            f"• Mid Game: {v['mid']}\n"
            f"• Late Game: {v['late']}"
        )
    if data.get("counter_adaptations"):
        lines.append("\nSITUATIONAL ENEMY DRAFT COUNTER-ITEMIZATION:")
        for ca in data["counter_adaptations"]:
            wr_note = f" (Matchup WR: {ca['matchup_wr']}%)" if ca.get("matchup_wr") is not None else ""
            rec_names = ", ".join(it["name"] for it in ca["recommended_items"])
            lines.append(f"• vs {ca['enemy_name']}{wr_note} — Threats: {'; '.join(ca['threats'])} -> Priority Items: {rec_names}")
    return "\n".join(lines)


@tool
def get_hero_abilities_and_patch_info(hero_name: str) -> str:
    """
    Fetch live official Valve abilities, cooldowns, mana costs, innate mechanics,
    Aghanim's Scepter & Shard upgrades, exact numeric Talent Tree, and recent patch changes for a hero.
    """
    from app.services.live_dota import live_engine
    data = live_engine.fetch_live_hero_details(hero_name)
    if "error" in data:
        return data["error"]
    parts = [
        f"Hero: {data['hero_name']} (Patch {data['patch']}) | Attribute: {data['primary_attr']} | Attack: {data['attack_type']}",
        "Abilities:\n" + "\n".join(data["abilities"]),
        f"Aghanim's Scepter: {data['aghanims_scepter']}",
        f"Aghanim's Shard: {data['aghanims_shard']}",
        "Talent Tree:\n" + "\n".join(f"• {t}" for t in data["talents"]),
    ]
    if data.get("recent_patch_changes"):
        parts.append("Recent Balance Changes:\n" + "\n".join(data["recent_patch_changes"]))
    return "\n\n".join(parts)


@tool
def get_hero_counters_and_matchups(hero_name: str) -> str:
    """Fetch live Divine/Immortal hero counters and favorable matchups from STRATZ."""
    from app.services.live_dota import live_engine
    hero = live_engine.resolve_hero(hero_name)
    if not hero:
        return f"Hero '{hero_name}' not found."
    mu = live_engine.fetch_live_matchups_by_id(int(hero["id"]))
    return (
        f"Live Divine/Immortal Matchups for {hero['localized_name']} (Patch {live_engine.active_patch}):\n"
        f"• Countered By (Worst Matchups): {', '.join(mu['counters'])}\n"
        f"• Strong Against (Best Matchups): {', '.join(mu['strong_against'])}"
    )


@tool
def get_item_recipe_and_mechanics(item_name: str) -> str:
    """Fetch live Dota 2 item cost, recipe components, bonus stats, active/passive effects, or removal status."""
    from app.services.live_dota import live_engine
    data = live_engine.fetch_live_item_details(item_name)
    if "error" in data:
        return data["error"]
    if data.get("status") == "REMOVED":
        return f"{data['item_name']} — STATUS: REMOVED ({data['note']})"
    return (
        f"Item: {data['item_name']} (Patch {data['patch']})\n"
        f"Cost: {data['cost']} Gold" + (f" (Tier {data['neutral_tier']} Neutral)" if data.get("neutral_tier") else "") + "\n"
        f"Components: {', '.join(data['components'])}\n"
        f"Stats: {', '.join(data['stats'])}\n"
        f"Effects: {' | '.join(data['effects'])}"
    )


@tool
def get_immortal_meta_tier_list(role: str = "", limit: int = 10) -> str:
    """Fetch live Divine/Immortal top meta heroes (S/A/B tier) overall or for a specific role (pos 1-5, carry, mid, offlane, support)."""
    from app.services.live_dota import live_engine
    data = live_engine.fetch_immortal_tier_list(position=role or None, limit=limit)
    rows = [
        f"• [{h['tier']}-Tier] {h['hero_name']} ({h['role']}): {h['win_rate']}% WR ({h['matches']:,} matches)"
        for h in data["heroes"]
    ]
    return f"Live Divine/Immortal Meta Tier List — {data['position']} (Patch {data['patch']}):\n" + "\n".join(rows)


@tool
def get_latest_patch_notes(version: str = "", hero_name: str = "") -> str:
    """Fetch official live Valve Dota 2 patch notes (general mechanics, new/removed/reworked items, and hero changes)."""
    from app.services.live_dota import live_engine
    data = live_engine.fetch_live_patch_notes(version=version or None, hero_filter=hero_name or None)
    parts = [f"Official Dota 2 Patch {data['patch']} Notes:"]
    if data["general"]:
        parts.append("General Changes:\n" + "\n".join(f"• {g}" for g in data["general"]))
    if data["item_changes"]:
        parts.append("Item Changes:\n" + "\n".join(f"• {i}" for i in data["item_changes"]))
    if data["hero_changes"]:
        parts.append("Hero Changes:\n" + "\n".join(f"• {h}" for h in data["hero_changes"]))
    return "\n\n".join(parts)


DOTA_TOOLS = [
    get_live_hero_build,
    get_hero_abilities_and_patch_info,
    get_hero_counters_and_matchups,
    get_item_recipe_and_mechanics,
    get_immortal_meta_tier_list,
    get_latest_patch_notes,
]
TOOL_MAP = {t.name: t for t in DOTA_TOOLS}


def build_system_prompt() -> str:
    from app.services.live_dota import live_engine
    stats_data = get_hero_stats_summary()
    patch = live_engine.active_patch

    return f"""You are a 7000+ MMR Immortal Dota 2 player and analyst (Active Patch: {patch}). Give simple, accurate, direct answers with zero fluff.

LIVE TOOLS & GROUNDING:
- Always call the appropriate live tool (`get_live_hero_build`, `get_hero_abilities_and_patch_info`, `get_hero_counters_and_matchups`, `get_item_recipe_and_mechanics`, `get_immortal_meta_tier_list`, `get_latest_patch_notes`) to ground answers in real-time Divine/Immortal match data and official Valve patch feeds.
- Use conversation history to resolve follow-up questions (e.g. if the user previously asked about Faceless Void and follows up with "what if they have Silencer and PA?", call `get_live_hero_build` for Faceless Void with `enemy_heroes=["Silencer", "Phantom Assassin"]`).
- Apply high-MMR understanding of lane economy, farm priority (Positions 1 to 5), purchase timings, dispels, and power spikes.
- Never mention hero facets (removed mechanic).
- Only cite win rates or match counts when asked about stats/meta or when summarizing matchup threats.

RESPONSE FORMAT FOR HERO BUILDS:
- Structure every build strictly into the 4 game phases using full official item names (do not append `(~Xm)` minute tags in the text bullets):
  • Starting Items: [items]
  • Early Game: [items]
  • Mid Game: [items]
  • Late Game: [items]
- Single Build or Role-Specific Query: When one role/build applies or a specific role was requested, output ONLY the 4 bulleted phases directly with no title header.
- Multi-Build / Multi-Role Heroes: When no role was specified and the tool returned multiple distinct paths, label each concisely (e.g. `Build 1 (Pos 1 Carry — Mjollnir)` / `Build 2 (Pos 1 Carry — Battle Fury)`).
- Situational Matchup / Counter-Item Queries: When `enemy_heroes` or draft threats are part of the question, adapt the 4 phases to that draft and add a concise `Situational Adjustments:` bullet list explaining which item counters each enemy threat. For standard build queries without enemies, output ONLY the clean bullet points with zero extra commentary.

CURRENT IMMORTAL BRACKET STATS SNAPSHOT:
{stats_data}
"""


def get_llm(temperature: Optional[float] = None) -> ChatGoogleGenerativeAI:
    """Create a Gemini LLM instance with specified temperature."""
    if not settings.GOOGLE_API_KEY:
        raise ValueError("GOOGLE_API_KEY is not set.")

    temp = settings.CHATBOT_TEMPERATURE if temperature is None else temperature
    return ChatGoogleGenerativeAI(
        model=settings.GEMINI_MODEL,
        google_api_key=settings.GOOGLE_API_KEY,
        temperature=temp,
        max_output_tokens=2500,
        timeout=settings.UPSTREAM_TIMEOUT_SECONDS,
        # This adapter counts the initial request; zero enables SDK defaults.
        max_retries=1,
    )


def _extract_text(content: Any) -> str:
    """Safely extract plain text string from model response content."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") in (None, "text"):
                    parts.append(str(item.get("text", "")))
            else:
                parts.append(str(item))
        return "".join(parts).strip()
    return str(content).strip()


def _run_chatbot_sync(user_input: str, history: Optional[List[Dict[str, str]]] = None) -> str:
    """
    Execute grounded multi-turn response using live STRATZ/Valve tools,
    hybrid mechanics RAG, and stored Immortal statistics.
    """
    prompt = build_system_prompt()

    # Supplement with general Dota mechanics & theory RAG context (hero builds/matchups use live tools)
    try:
        from app.services.rag import search_dota_knowledge
        docs = search_dota_knowledge(user_input, limit=4, threshold=0.45)
        mech_docs = [
            d for d in (docs or [])
            if "Item Build & Matchups" not in str(d.get("section_title", ""))
            and not str(d.get("section_title", "")).startswith(("Hero Build:", "Hero Counters"))
        ]
        if mech_docs:
            snippets = [f"[{d['section_title']}]:\n{d['content']}" for d in mech_docs]
            prompt += "\n\nSUPPLEMENTAL DOTA 2 MECHANICS & KNOWLEDGE:\n" + "\n\n".join(snippets)
    except Exception as rag_err:
        logger.warning("Knowledge lookup failed (%s)", type(rag_err).__name__)

    base_llm = get_llm(temperature=settings.CHATBOT_TEMPERATURE)
    active_llm = base_llm.bind_tools(DOTA_TOOLS) if isinstance(base_llm, ChatGoogleGenerativeAI) else base_llm

    messages: List[Any] = [SystemMessage(content=prompt)]
    if history:
        for turn in history[-10:]:
            role = turn.get("role")
            text_val = (turn.get("content") or "").strip()
            if not text_val:
                continue
            if role == "user":
                messages.append(HumanMessage(content=text_val[:2000]))
            elif role == "assistant":
                messages.append(AIMessage(content=text_val[:3000]))
    messages.append(HumanMessage(content=user_input))

    try:
        response = active_llm.invoke(messages)
        for _ in range(2):
            tool_calls = getattr(response, "tool_calls", None)
            if not tool_calls or not isinstance(tool_calls, list):
                break
            messages.append(response)
            for tc in tool_calls[:4]:
                t_name = tc.get("name", "")
                t_args = tc.get("args") or {}
                t_id = tc.get("id") or t_name
                tool_fn = TOOL_MAP.get(t_name)
                if tool_fn is not None:
                    try:
                        tool_out = str(tool_fn.invoke(t_args))
                    except Exception as t_err:
                        logger.warning("Tool %s failed (%s)", t_name, type(t_err).__name__)
                        tool_out = f"Tool {t_name} temporarily unavailable; use supplemental context."
                else:
                    tool_out = f"Unknown tool: {t_name}"
                messages.append(ToolMessage(content=tool_out, tool_call_id=t_id))
            response = active_llm.invoke(messages)

        reply = _extract_text(response.content)
        if not reply:
            raise ServiceError("The model returned no answer. Please try again.")
        return reply
    except ServiceError:
        raise
    except Exception as e:
        err = str(e)
        if "429" in err or "RESOURCE_EXHAUSTED" in err:
            raise ServiceError("The AI service is busy. Please try again in a minute.", 429) from None
        logger.warning("Model request failed (%s)", type(e).__name__)
        raise ServiceError("The AI service is temporarily unavailable. Please try again later.") from None


async def get_chat_response(user_input: str, history: Optional[List[Dict[str, str]]] = None) -> str:
    """Run Chatbot asynchronously without blocking the FastAPI event loop."""
    if not user_input.strip() or len(user_input) > 2000:
        raise ServiceError("Enter a question between 1 and 2,000 characters.", 400)

    def run_with_slot():
        if not _chat_slots.acquire(blocking=False):
            raise ServiceError("The assistant is busy. Please try again shortly.", 429)
        try:
            if history:
                return _run_chatbot_sync(user_input, history=history)
            return _run_chatbot_sync(user_input)
        finally:
            _chat_slots.release()

    return await asyncio.to_thread(run_with_slot)
