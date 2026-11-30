-- Run once on an existing installation before deploying L2 Supabase caching.
BEGIN;
CREATE TABLE IF NOT EXISTS public.live_api_cache (
    cache_key TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS live_api_cache_expires_idx ON public.live_api_cache (expires_at);
ALTER TABLE public.live_api_cache ENABLE ROW LEVEL SECURITY;
DO $$
DECLARE client_role TEXT;
BEGIN
    FOREACH client_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = client_role) THEN
            EXECUTE format('REVOKE ALL ON TABLE public.live_api_cache FROM %I', client_role);
        END IF;
    END LOOP;
END $$;
COMMIT;
