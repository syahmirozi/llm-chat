"""
conftest.py — in-memory SQLite test setup using StaticPool.

The key insight: SQLite :memory: databases are per-connection. Without
StaticPool, every session.connect() call opens a NEW empty database, so
tables created by create_all() are invisible to requests. StaticPool
forces all connections to share the same in-memory database.
"""
import os
import sys

BACKEND = os.path.join(os.path.dirname(__file__), "..", "backend")
sys.path.insert(0, BACKEND)

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# StaticPool: all connections share one in-memory database
TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=TEST_ENGINE)

import database as db_module
import models  # registers Session + Message to Base
db_module.Base.metadata.create_all(bind=TEST_ENGINE)

from main import app
from database import get_db

def override_get_db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()

app.dependency_overrides[get_db] = override_get_db
db_module.SessionLocal = TestingSessionLocal
