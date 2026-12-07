import sqlite3
from pathlib import Path

import pytest

from rbac_agent import db
from rbac_agent.policy import Principal

USER1 = Principal("u1", "user1@acme.test", "Mock User 1", "pii_reader", "acme")
USER2 = Principal("u2", "user2@acme.test", "Mock User 2", "support_basic", "acme")
USER3 = Principal("u3", "user3@globex.test", "Mock User 3", "pii_reader", "globex")
NO_ROLE = Principal("u4", "nobody@acme.test", "No Role", "", "acme")


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "test.db"
    with db.session(path) as conn:
        db.init_db(conn, seed=True)
    return path


@pytest.fixture
def conn(db_path: Path) -> sqlite3.Connection:
    c = db.connect(db_path)
    yield c
    c.close()
