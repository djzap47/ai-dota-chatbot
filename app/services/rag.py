import logging
import re
from sqlalchemy import text
from app.config import settings
from app.database import SessionLocal
from app.services.embeddings import generate_embedding, get_genai_client

logger = logging.getLogger(__name__)

STOP_WORDS = {
    "what", "should", "build", "builds", "item", "items", "best", "play", "guide",
    "hero", "heroes", "dota", "current", "when", "with", "does", "from", "game",
    "like", "order", "meta", "timing", "timings", "tell", "about", "buy", "buying",
    "get", "getting", "purchase", "purchases", "suggest", "give", "for", "the",
    "you", "can", "how", "make", "take", "taking", "show", "who", "why", "are",
    "and", "not", "into", "this", "that", "have", "has", "was", "were", "will",
    "good", "bad", "top", "most", "right", "now", "much", "many", "cost",
}

DOTA_ALIASES = {
    "am": "anti-mage",
    "antimage": "anti-mage",
    "pa": "phantom assassin",
    "wk": "wraith king",
    "qop": "queen of pain",
    "sf": "shadow fiend",
    "ta": "templar assassin",
    "ck": "chaos knight",
    "dk": "dragon knight",
    "pl": "phantom lancer",
    "cm": "crystal maiden",
    "wd": "witch doctor",
    "od": "outworld devourer",
    "dp": "death prophet",
    "ns": "night stalker",
    "sb": "spirit breaker",
    "bara": "spirit breaker",
    "bh": "bounty hunter",
    "et": "elder titan",
    "ww": "winter wyvern",
    "mk": "monkey king",
    "pb": "primal beast",
    "np": "nature's prophet",
    "furion": "nature's prophet",
    "naix": "lifestealer",
    "wr": "windranger",
    "aa": "ancient apparition",
    "tb": "terrorblade",
    "lc": "legion commander",
    "kotl": "keeper of the light",
    "potm": "mirana",
    "fv": "faceless void",
    "aw": "arc warden",
    "wisp": "io",
    "necro": "necrophos",
    "alch": "alchemist",
    "jugg": "juggernaut",
    "pango": "pangolier",
    "timber": "timbersaw",
    "bristle": "bristleback",
    "veno": "venomancer",
    "bkb": "black king bar",
    "mom": "mask of madness",
    "bf": "battle fury",
    "hex": "scythe of vyse",
    "mkb": "monkey king bar",
    "sny": "sange and yasha",
    "kns": "kaya and sange",
    "ynk": "yasha and kaya",
    "ac": "assault cuirass",
    "aghs": "aghanim",
    "bots": "boots of travel",
    "deso": "desolator",
    "skadi": "eye of skadi",
}

BUILD_INTENT_TERMS = {
    "buy", "buying", "build", "builds", "item", "items", "purchase", "starting",
    "early", "mid", "late", "carry", "offlane", "support", "pos", "position",
    "counter", "counters", "matchup", "matchups", "against", "versus",
}
ABILITY_INTENT_TERMS = {
    "ability", "abilities", "skill", "skills", "scepter", "shard", "aghanim",
    "aghanims", "aghs", "talent", "talents", "innate", "ult", "ultimate",
    "cooldown", "mana", "dispel", "pierce",
}
PATCH_INTENT_TERMS = {
    "patch", "7.42", "7.42a", "7.41", "buff", "buffed", "nerf", "nerfed",
    "changed", "changes", "rework", "reworked", "update", "notes",
}


def _expand_aliases(query: str) -> str:
    lowered = re.sub(r"['\u2019]s\b", "", query[:2000].lower())
    tokens = re.findall(r"[a-z0-9]+(?:[.'-][a-z0-9]+)*", lowered)
    expanded = []
    for tok in tokens:
        clean = tok.replace("'", "")
        expanded.append(DOTA_ALIASES.get(clean, clean))
    return " ".join(expanded)


def extract_keywords(query):
    expanded = _expand_aliases(query)
    raw_tokens = re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", expanded.replace("'", ""))
    keywords = []
    for word in raw_tokens:
        if word == "io" or (len(word) >= 3 and word not in STOP_WORDS):
            keywords.append(word)
    return list(dict.fromkeys(keywords))[:8]


def search_dota_knowledge(query, limit=4, threshold=0.45):
    """At most three bounded SELECTs, with matching-model semantic retrieval."""
    limit = max(0, min(limit, 20))
    if not limit:
        return []
    results = []
    seen = set()

    expanded = _expand_aliases(query)
    raw_words = set(re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", query[:2000].lower().replace("'", "")))
    keywords = extract_keywords(query)
    match_io = "io" in keywords
    patterns = [f"%{word}%" for word in keywords if word != "io"]
    padded_query = " " + re.sub(r"[^a-z0-9]+", " ", expanded.replace("'", "")) + " "

    prefer_patch = bool(raw_words & PATCH_INTENT_TERMS)
    prefer_abilities = bool(raw_words & ABILITY_INTENT_TERMS)
    prefer_build = bool(raw_words & BUILD_INTENT_TERMS) and not prefer_abilities

    def append_rows(rows, minimum=None):
        for row in rows:
            if len(results) >= limit:
                break
            if minimum is not None and row["similarity"] < minimum:
                continue
            key = (row["hero_name"], row["section_title"])
            if key not in seen:
                results.append(dict(row))
                seen.add(key)

    try:
        with SessionLocal() as db:
            if patterns or match_io:
                rows = db.execute(text(r"""
                    SELECT hero_name, section_title, content, 1.0 AS similarity
                    FROM hero_documents
                    WHERE (:match_io AND hero_name = 'Io')
                       OR (:has_patterns AND (
                            replace(hero_name, '''', '') ILIKE ANY(CAST(:patterns AS text[]))
                            OR replace(section_title, '''', '') ILIKE ANY(CAST(:patterns AS text[]))
                       ))
                    ORDER BY
                        CASE
                            WHEN (:match_io AND hero_name = 'Io') THEN 0
                            WHEN length(trim(regexp_replace(regexp_replace(lower(hero_name), '''s\y', '', 'g'), '[^a-z0-9]+', ' ', 'g'))) >= 3
                                 AND :padded_query LIKE '% ' || trim(regexp_replace(regexp_replace(lower(hero_name), '''s\y', '', 'g'), '[^a-z0-9]+', ' ', 'g')) || ' %'
                                 AND section_title LIKE hero_name || ' - %'
                            THEN 0
                            WHEN length(trim(regexp_replace(regexp_replace(lower(hero_name), '''s\y', '', 'g'), '[^a-z0-9]+', ' ', 'g'))) >= 3
                                 AND :padded_query LIKE '% ' || trim(regexp_replace(regexp_replace(lower(hero_name), '''s\y', '', 'g'), '[^a-z0-9]+', ' ', 'g')) || ' %'
                            THEN 1
                            ELSE 2
                        END,
                        (SELECT count(*) FROM unnest(CAST(:patterns AS text[])) AS p
                         WHERE replace(hero_name, '''', '') ILIKE p
                            OR replace(section_title, '''', '') ILIKE p) DESC,
                        CASE
                            WHEN :prefer_patch AND (hero_name ILIKE 'Patch%' OR section_title ILIKE '%Patch%') THEN 0
                            WHEN :prefer_build AND section_title ILIKE '%Item Build%' THEN 0
                            WHEN :prefer_abilities AND section_title ILIKE '%Abilities%' THEN 0
                            ELSE 1
                        END,
                        updated_at DESC,
                        section_title
                    LIMIT :limit
                """), {
                    "match_io": match_io,
                    "has_patterns": bool(patterns),
                    "patterns": patterns or [""],
                    "padded_query": padded_query,
                    "prefer_patch": prefer_patch,
                    "prefer_build": prefer_build,
                    "prefer_abilities": prefer_abilities,
                    "limit": limit,
                }).mappings().all()
                append_rows(rows)
                # Release the read connection before a provider request.
                db.rollback()
            if len(results) >= limit:
                return results

            vector_matched = False
            try:
                vector = generate_embedding(query[:2000])
                rows = db.execute(text("""
                    SELECT hero_name, section_title, content,
                           1 - (embedding <=> CAST(:vector AS vector)) AS similarity
                    FROM hero_documents
                    WHERE embedding IS NOT NULL AND embedding_model = :model
                      AND 1 - (embedding <=> CAST(:vector AS vector)) >= :threshold
                    ORDER BY embedding <=> CAST(:vector AS vector), section_title
                    LIMIT :limit
                """), {"vector": str(vector), "model": settings.EMBEDDING_MODEL,
                       "threshold": threshold, "limit": limit}).mappings().all()
                if rows:
                    vector_matched = True
                append_rows(rows, threshold)
            except Exception as error:
                # PostgreSQL rejects further statements in a failed transaction.
                db.rollback()
                logger.warning("Vector retrieval unavailable (%s)", type(error).__name__)

            if len(results) < limit and patterns and threshold <= 0.85:
                rows = db.execute(text("""
                    SELECT hero_name, section_title, content, 0.85 AS similarity
                    FROM hero_documents
                    WHERE replace(section_title, '''', '') ILIKE ANY(CAST(:patterns AS text[]))
                       OR replace(content, '''', '') ILIKE ANY(CAST(:patterns AS text[]))
                    ORDER BY
                        (SELECT count(*) FROM unnest(CAST(:patterns AS text[])) AS p
                         WHERE replace(section_title, '''', '') ILIKE p
                            OR replace(content, '''', '') ILIKE p) DESC,
                        updated_at DESC,
                        section_title
                    LIMIT :limit
                """), {"patterns": patterns, "limit": limit}).mappings().all()
                append_rows(rows, threshold)
    except Exception as error:
        logger.warning("Knowledge retrieval unavailable (%s)", type(error).__name__)
    return results


def search_liquipedia_knowledge(query, limit=3, threshold=0.50):
    return search_dota_knowledge(query, limit=limit, threshold=threshold)
