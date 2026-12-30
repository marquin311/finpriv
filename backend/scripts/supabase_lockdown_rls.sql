-- ============================================================================
-- FinPriv — Supabase RLS Lockdown
-- Execute no SQL Editor do Supabase APOS rodar `alembic upgrade head`.
-- Bloqueia 100% do acesso publico via Data API (roles anon/authenticated).
-- O backend FastAPI continua operando normalmente via conexao PostgreSQL SSL.
-- ============================================================================

DO $$
DECLARE
    tbl text;
    tables text[] := ARRAY[
        'users',
        'login_attempts',
        'categories',
        'mcc_mappings',
        'accounts',
        'categorization_rules',
        'transactions',
        'debts',
        'goals',
        'budgets',
        'pluggy_items',
        'investments',
        'investment_yields',
        'investor_profiles',
        'investment_snapshots',
        'goal_investment_links',
        'ai_memory',
        'ai_chat_messages',
        'sync_logs',
        'push_subscriptions',
        'notification_preferences',
        'alert_logs',
        'alembic_version'
    ];
BEGIN
    FOREACH tbl IN ARRAY tables LOOP
        IF EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = tbl
        ) THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
            EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon, authenticated;', tbl);
        END IF;
    END LOOP;
END $$;
