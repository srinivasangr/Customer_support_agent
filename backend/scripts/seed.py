"""Reset the database to the demo data and build the policy search index.

Run from the backend folder:  uv run python -m scripts.seed
Works on SQLite and PostgreSQL, and while the server is running.
"""

import json
import sqlite3
from pathlib import Path

from sqlalchemy import inspect, text

from app.auth import hash_password
from app.db import engine, transaction
from app.kb.index import build_index
from app.settings import DATA_DIR, settings

SCHEMA_FILE = DATA_DIR / "schema.sql"
DATASET_FILE = DATA_DIR / "seed" / "dataset.json"


def reset_database() -> None:
    schema = SCHEMA_FILE.read_text(encoding="utf-8")
    if engine.dialect.name == "postgresql":
        _reset_postgres(schema)
    else:
        _reset_sqlite(schema)


def _reset_postgres(schema: str) -> None:
    with transaction() as conn:
        conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        for table in inspect(conn).get_table_names():
            # LangGraph's memory tables are emptied, not dropped: a running server has already set them up.
            if table.startswith("checkpoint"):
                conn.exec_driver_sql(f'DELETE FROM "{table}"')
            else:
                conn.exec_driver_sql(f'DROP TABLE "{table}" CASCADE')
        conn.exec_driver_sql(schema)
        conn.exec_driver_sql(f"ALTER TABLE policy_chunks ALTER COLUMN embedding TYPE "
                             f"vector({settings.embedding_dimensions}) USING embedding::vector")
        conn.exec_driver_sql("CREATE INDEX idx_policy_chunks_embedding ON policy_chunks "
                             "USING hnsw (embedding vector_cosine_ops)")


def _reset_sqlite(schema: str) -> None:
    raw = engine.raw_connection()
    try:
        raw.execute("PRAGMA foreign_keys = OFF")
        tables = [row[0] for row in raw.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        for table in tables:
            raw.execute(f'DROP TABLE "{table}"')
        raw.executescript(schema)
        raw.commit()
    finally:
        raw.close()
    memory = Path(settings.checkpoint_path)
    if memory.exists():
        with sqlite3.connect(memory) as conn:
            for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
                conn.execute(f'DELETE FROM "{table}"')


def table_rows(dataset: dict) -> list[tuple[str, list[dict]]]:
    """Every table and its rows, in the order they must be inserted."""
    orders = dataset["orders"]
    payments = [dict(p, order_id=o["id"]) for o in orders for p in o["payments"]]
    shipments = [dict(o["shipment"], order_id=o["id"]) for o in orders if o["shipment"]]
    return [
        ("customers", [dict(c, permissions=json.dumps(c["permissions"]),
                            password_hash=hash_password(c["demo_password"])) for c in dataset["customers"]]),
        ("staff_users", [dict(s, password_hash=hash_password(s["demo_password"])) for s in dataset["staff_users"]]),
        ("addresses", dataset["addresses"]),
        ("products", dataset["products"]),
        ("orders", orders),
        ("order_items", [dict(i, order_id=o["id"]) for o in orders for i in o["items"]]),
        ("order_events", [dict(e, order_id=o["id"]) for o in orders for e in o["status_history"]]),
        ("payments", payments),
        ("shipments", shipments),
        ("shipment_events", [dict(e, shipment_id=s["id"]) for s in shipments for e in s["events"]]),
        ("cancellations", [dict(c, order_id=o["id"]) for o in orders for c in o["cancellations"]]),
        ("returns", [r for o in orders for r in o["returns"]]),
        ("refunds", dataset["refunds"]),
        ("transactions", [dict(t, payment_id=p["id"], order_id=p["order_id"])
                          for p in payments for t in p["transactions"]]),
        ("wallets", dataset["wallets"]),
        ("wallet_transactions", dataset["wallet_transactions"]),
        ("support_tickets", dataset["support_tickets"]),
        ("ticket_activity", dataset["ticket_activity"]),
    ]


def load_dataset() -> dict[str, int]:
    dataset = json.loads(DATASET_FILE.read_text(encoding="utf-8"))
    counts = {}
    with transaction() as conn:
        inspector = inspect(conn)
        for table, rows in table_rows(dataset):
            columns = [c["name"] for c in inspector.get_columns(table)]
            used = [c for c in columns if any(c in row for row in rows)]
            sql = f"INSERT INTO {table} ({', '.join(used)}) VALUES ({', '.join(':' + c for c in used)})"
            for row in rows:
                conn.execute(text(sql), {c: row.get(c) for c in used})
            counts[table] = len(rows)
    return counts


def seed_if_empty() -> bool:
    """First start of a fresh database: create the tables and load the demo data. Several server instances can
    start at once, so on PostgreSQL a lock makes sure only one of them does it. True if it seeded."""
    def empty() -> bool:
        with engine.connect() as conn:
            return not inspect(conn).has_table("customers")

    if not empty():
        return False
    if engine.dialect.name != "postgresql":
        main()
        return True
    with engine.connect() as lock:
        lock.exec_driver_sql("SELECT pg_advisory_lock(424242)")
        try:
            if not empty():
                return False
            main()
            return True
        finally:
            lock.exec_driver_sql("SELECT pg_advisory_unlock(424242)")


def main() -> None:
    reset_database()
    counts = load_dataset()
    counts["policy_chunks"] = build_index()
    print(f"Database ready: {engine.url.render_as_string(hide_password=True)}")
    for table, count in counts.items():
        print(f"  {table:<20} {count}")


if __name__ == "__main__":
    main()
