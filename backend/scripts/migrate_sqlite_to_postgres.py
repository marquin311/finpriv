"""Migrate FinPriv data safely from local SQLite to Supabase PostgreSQL.

Usage:
    python scripts/migrate_sqlite_to_postgres.py --target-url "postgresql://..."
"""
import argparse
import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, create_engine, inspect, select, text

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.database import normalize_database_url  # noqa: E402

TABLE_ORDER = [
    "users",
    "login_attempts",
    "categories",
    "mcc_mappings",
    "accounts",
    "categorization_rules",
    "transactions",
    "debts",
    "goals",
    "budgets",
    "pluggy_items",
    "investments",
    "investment_yields",
    "investor_profiles",
    "investment_snapshots",
    "goal_investment_links",
    "ai_memory",
    "ai_chat_messages",
    "sync_logs",
    "push_subscriptions",
    "notification_preferences",
    "alert_logs",
]


def run_migration(source_url: str, target_url: str, truncate_target: bool = False) -> None:
    norm_source = normalize_database_url(source_url)
    norm_target = normalize_database_url(target_url)

    # 1. Run Alembic migrations on target PostgreSQL
    os.environ["DATABASE_URL"] = norm_target
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.attributes["target_url"] = norm_target
    alembic_cfg.set_main_option("sqlalchemy.url", norm_target.replace("%", "%%"))
    command.upgrade(alembic_cfg, "head")

    src_engine = create_engine(norm_source, future=True)
    dst_engine = create_engine(norm_target, future=True, pool_pre_ping=True)

    src_meta = MetaData()
    src_meta.reflect(bind=src_engine)
    dst_meta = MetaData()
    dst_meta.reflect(bind=dst_engine)

    src_tables = set(inspect(src_engine).get_table_names())
    dst_tables = set(inspect(dst_engine).get_table_names())

    if "users" not in src_tables:
        raise RuntimeError(f"Tabela 'users' nao encontrada na origem ({norm_source}).")
    if "users" not in dst_tables or "transactions" not in dst_tables:
        raise RuntimeError(
            "Alembic nao criou as tabelas no banco de destino. Verifique a TARGET_DATABASE_URL."
        )

    with src_engine.connect() as src_conn, dst_engine.begin() as dst_conn:
        if truncate_target and not norm_target.startswith("sqlite"):
            for tbl in reversed(TABLE_ORDER):
                if tbl in dst_tables:
                    dst_conn.execute(text(f'TRUNCATE TABLE "{tbl}" RESTART IDENTITY CASCADE'))

        print("=== Migracao SQLite -> PostgreSQL (somente contagens, zero PII) ===")
        for tbl_name in TABLE_ORDER:
            if tbl_name not in src_tables or tbl_name not in dst_tables:
                continue
            src_tbl = src_meta.tables[tbl_name]
            dst_tbl = dst_meta.tables[tbl_name]
            common_cols = [c.name for c in src_tbl.columns if c.name in dst_tbl.columns]

            rows = [dict(r) for r in src_conn.execute(select(src_tbl)).mappings().all()]
            if not rows:
                print(f"  {tbl_name}: 0 registros")
                continue

            if tbl_name == "categories":
                rows.sort(key=lambda r: (r.get("parent_id") is not None, r.get("id") or 0))

            filtered_rows = [{k: row.get(k) for k in common_cols} for row in rows]
            if not norm_target.startswith("sqlite"):
                # Insert idempotently in chunks using ON CONFLICT DO NOTHING
                from sqlalchemy.dialects.postgresql import insert as pg_insert

                chunk_size = 200
                for start_idx in range(0, len(filtered_rows), chunk_size):
                    chunk = filtered_rows[start_idx : start_idx + chunk_size]
                    stmt = pg_insert(dst_tbl).values(chunk).on_conflict_do_nothing()
                    dst_conn.execute(stmt)
                if "id" in dst_tbl.columns:
                    dst_conn.execute(
                        text(
                            f"SELECT setval(pg_get_serial_sequence('\"{tbl_name}\"', 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM \"{tbl_name}\"), 1), true)"
                        )
                    )
            else:
                dst_conn.execute(dst_tbl.insert(), filtered_rows)

            dst_count = dst_conn.execute(text(f'SELECT COUNT(*) FROM "{tbl_name}"')).scalar()
            print(f"  {tbl_name}: origem={len(rows)} -> destino={dst_count}")

    print("Concluido! Lembre-se de executar backend/scripts/supabase_lockdown_rls.sql no SQL Editor do Supabase.")


def main() -> None:
    default_sqlite = f"sqlite:///{(BACKEND_DIR / 'data' / 'finance.db').as_posix()}"
    parser = argparse.ArgumentParser(description="Migra dados do SQLite local para PostgreSQL (Supabase).")
    parser.add_argument("--source-url", default=default_sqlite)
    parser.add_argument("--target-url", default=os.environ.get("TARGET_DATABASE_URL", ""))
    parser.add_argument("--truncate-target", action="store_true")
    args = parser.parse_args()

    if not args.target_url.strip():
        print("ERRO: informe --target-url ou a variavel TARGET_DATABASE_URL.", file=sys.stderr)
        sys.exit(1)

    run_migration(args.source_url, args.target_url, truncate_target=args.truncate_target)


if __name__ == "__main__":
    main()
