import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker

from . import config as _config  # noqa: F401 — загружает backend/.env
from .config import get_database_url

DATABASE_URL = get_database_url()

@event.listens_for(Engine, 'connect')
def _sqlite_lower(connection, _record):
    # SQLite's built-in lower only handles ASCII. Keep catalogue queries
    # identical to PostgreSQL for Cyrillic search in local and test databases.
    if isinstance(connection, sqlite3.Connection):
        connection.create_function('lower', 1, lambda value:
            None if value is None else str(value).lower(), deterministic=True)


engine = create_engine(DATABASE_URL, future=True, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()
