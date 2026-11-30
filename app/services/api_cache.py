"""
Second-level (L2) persistent JSONB cache in Supabase (`live_api_cache`).
Accelerates serverless cold starts by serving recently cached STRATZ/Valve/OpenDota
responses from PostgreSQL before falling back to upstream APIs.
"""

import json
import logging
import random
from typing import Any, Optional

from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal

logger = logging.getLogger(__name__)


def get_cached_payload(cache_key: str) -> Optional[Any]:
    """Fetch a fresh (unexpired) cached JSON payload from Supabase, or None on miss/unconfigured DB."""
    if not cache_key or not settings.SUPABASE_DB_URL:
        return None
    db = None
    try:
        db = SessionLocal()
        row = db.execute(
            text(
                "SELECT payload FROM public.live_api_cache "
                "WHERE cache_key = :k AND expires_at > NOW() LIMIT 1"
            ),
            {"k": cache_key},
        ).fetchone()
        if not row:
            return None
        val = row[0]
        if isinstance(val, str):
            return json.loads(val)
        return val
    except Exception as err:
        logger.debug("L2 cache read skipped (%s)", type(err).__name__)
        return None
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


def set_cached_payload(cache_key: str, payload: Any, ttl_seconds: int) -> None:
    """Upsert a JSON-serializable payload into Supabase with a TTL in seconds."""
    if not cache_key or ttl_seconds <= 0 or not settings.SUPABASE_DB_URL:
        return
    db = None
    try:
        serialized = json.dumps(payload)
        db = SessionLocal()
        db.execute(
            text(
                "INSERT INTO public.live_api_cache (cache_key, payload, expires_at, updated_at) "
                "VALUES (:k, CAST(:p AS jsonb), NOW() + (:ttl * INTERVAL '1 second'), NOW()) "
                "ON CONFLICT (cache_key) DO UPDATE SET "
                "payload = EXCLUDED.payload, expires_at = EXCLUDED.expires_at, updated_at = NOW()"
            ),
            {"k": cache_key, "p": serialized, "ttl": int(ttl_seconds)},
        )
        # Opportunistically clean expired entries on ~4% of writes
        if random.randint(1, 25) == 1:
            db.execute(text("DELETE FROM public.live_api_cache WHERE expires_at <= NOW()"))
        db.commit()
    except Exception as err:
        logger.debug("L2 cache write skipped (%s)", type(err).__name__)
        if db is not None:
            try:
                db.rollback()
            except Exception:
                pass
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


def purge_expired_or_prefix(prefix: Optional[str] = None) -> None:
    """Delete expired cache entries and optionally any keys starting with `prefix`."""
    if not settings.SUPABASE_DB_URL:
        return
    db = None
    try:
        db = SessionLocal()
        if prefix:
            db.execute(
                text("DELETE FROM public.live_api_cache WHERE expires_at <= NOW() OR cache_key LIKE :pref"),
                {"pref": f"{prefix}%"},
            )
        else:
            db.execute(text("DELETE FROM public.live_api_cache WHERE expires_at <= NOW()"))
        db.commit()
    except Exception as err:
        logger.debug("L2 cache purge skipped (%s)", type(err).__name__)
        if db is not None:
            try:
                db.rollback()
            except Exception:
                pass
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
