"""SQLite schema, connection helper and deterministic seed data.

Every business table carries a tenant_id column. All reads in tools.py filter on the
tenant of the verified principal, so one tenant can never see another tenant's rows.
All PII below is fictitious.
"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id            INTEGER PRIMARY KEY,
    tenant_id     TEXT    NOT NULL,
    full_name     TEXT    NOT NULL,
    email         TEXT    NOT NULL,
    phone         TEXT    NOT NULL,
    street        TEXT    NOT NULL,
    city          TEXT    NOT NULL,
    date_of_birth TEXT    NOT NULL,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_customers_tenant ON customers(tenant_id);

CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY,
    tenant_id   TEXT    NOT NULL,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_date  TEXT    NOT NULL,
    product     TEXT    NOT NULL,
    quantity    INTEGER NOT NULL CHECK (quantity > 0),
    amount_sek  REAL    NOT NULL CHECK (amount_sek >= 0),
    status      TEXT    NOT NULL CHECK (status IN ('pending','shipped','delivered','cancelled'))
);
CREATE INDEX IF NOT EXISTS idx_orders_tenant ON orders(tenant_id);
CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY,
    ts         TEXT NOT NULL DEFAULT (datetime('now')),
    user_id    TEXT NOT NULL,
    role       TEXT NOT NULL,
    tenant_id  TEXT NOT NULL,
    tool       TEXT NOT NULL,
    arguments  TEXT NOT NULL,
    decision   TEXT NOT NULL CHECK (decision IN ('allowed','denied','error'))
);
"""

# (id, tenant, full_name, email, phone, street, city, date_of_birth)
CUSTOMERS = [
    (
        1,
        "acme",
        "Astrid Lindqvist",
        "astrid.lindqvist@example.com",
        "+46 70 000 11 01",
        "Storgatan 12",
        "Stockholm",
        "1988-03-14",
    ),
    (
        2,
        "acme",
        "Erik Johansson",
        "erik.johansson@example.com",
        "+46 70 000 11 02",
        "Kungsgatan 5",
        "Gothenburg",
        "1975-11-02",
    ),
    (
        3,
        "acme",
        "Fatima Hassan",
        "fatima.hassan@example.com",
        "+46 70 000 11 03",
        "Drottninggatan 44",
        "Uppsala",
        "1992-07-21",
    ),
    (
        4,
        "acme",
        "Lars Nilsson",
        "lars.nilsson@example.com",
        "+46 70 000 11 04",
        "Vasagatan 9",
        "Malmo",
        "1969-01-30",
    ),
    (
        5,
        "acme",
        "Chinwe Okafor",
        "chinwe.okafor@example.com",
        "+46 70 000 11 05",
        "Sveavagen 101",
        "Stockholm",
        "1995-09-08",
    ),
    (
        6,
        "acme",
        "Maja Berg",
        "maja.berg@example.com",
        "+46 70 000 11 06",
        "Linnegatan 3",
        "Gothenburg",
        "1983-05-17",
    ),
    (
        7,
        "globex",
        "Oskar Lund",
        "oskar.lund@example.com",
        "+46 70 000 22 01",
        "Hamngatan 7",
        "Linkoping",
        "1979-12-12",
    ),
    (
        8,
        "globex",
        "Sara Ek",
        "sara.ek@example.com",
        "+46 70 000 22 02",
        "Ostra Torggatan 2",
        "Karlstad",
        "1990-02-25",
    ),
    (
        9,
        "globex",
        "Ahmed Ali",
        "ahmed.ali@example.com",
        "+46 70 000 22 03",
        "Norra Vagen 18",
        "Umea",
        "1986-08-03",
    ),
]

# (id, tenant, customer_id, order_date, product, quantity, amount_sek, status)
ORDERS = [
    (101, "acme", 1, "2026-10-02", "Ergonomic Chair", 1, 2499.0, "delivered"),
    (102, "acme", 1, "2026-11-15", "Standing Desk", 1, 5990.0, "shipped"),
    (103, "acme", 2, "2026-10-20", "Monitor Arm", 2, 1398.0, "delivered"),
    (104, "acme", 3, "2026-11-01", "Ergonomic Chair", 1, 2499.0, "cancelled"),
    (105, "acme", 3, "2026-11-28", "Desk Lamp", 3, 897.0, "pending"),
    (106, "acme", 4, "2026-09-12", "Standing Desk", 1, 5990.0, "delivered"),
    (107, "acme", 5, "2026-11-30", "Monitor Arm", 1, 699.0, "pending"),
    (108, "acme", 6, "2026-12-01", "Desk Lamp", 1, 299.0, "shipped"),
    (109, "acme", 6, "2026-12-03", "Ergonomic Chair", 2, 4998.0, "pending"),
    (201, "globex", 7, "2026-10-05", "Server Rack", 1, 18990.0, "delivered"),
    (202, "globex", 8, "2026-11-11", "Network Switch", 4, 7960.0, "shipped"),
    (203, "globex", 9, "2026-11-25", "Server Rack", 1, 18990.0, "pending"),
]


def connect(path: Path | str) -> sqlite3.Connection:
    """Open a connection with foreign keys enforced and dict-like rows."""
    path = Path(path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def session(path: Path | str) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(conn: sqlite3.Connection, seed: bool = True) -> None:
    """Create tables and, if the database is empty, insert the seed data. Idempotent."""
    conn.executescript(SCHEMA)
    if seed and conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO customers (id, tenant_id, full_name, email, phone, street, city, "
            "date_of_birth) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            CUSTOMERS,
        )
        conn.executemany(
            "INSERT INTO orders (id, tenant_id, customer_id, order_date, product, quantity, "
            "amount_sek, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ORDERS,
        )
        log.info("Seeded %d customers and %d orders", len(CUSTOMERS), len(ORDERS))
    conn.commit()


def cli_seed() -> None:
    """Entry point for `rbac-agent-seed`: create and seed the local database."""
    from rbac_agent.config import get_settings

    logging.basicConfig(level="INFO")
    settings = get_settings()
    with session(settings.database_path) as conn:
        init_db(conn, seed=True)
    print(f"Database ready at {settings.database_path}")
