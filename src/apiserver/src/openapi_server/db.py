"""Centralized database access with connection pooling.

The API server talks to two logical databases:

* ``discoverydb`` — via ``mysql-connector-python`` (MEC/tile registry).
* ``dataflowdb``  — via SQLAlchemy Core (dataflow catalogue / topics).

Previously every controller built its own engine at import time and opened a
new connection per call (no pooling, connections leaked, ``READ UNCOMMITTED``).
This module creates engines lazily, pools connections, uses ``READ COMMITTED``
and hands out connections through context managers so they are always returned
to the pool and committed/rolled back deterministically.

Configuration comes from environment variables; a missing variable raises a
clear ``RuntimeError`` instead of a ``KeyError`` deep in a request.
"""
import os
import logging
from contextlib import contextmanager

import sqlalchemy as db
from sqlalchemy import URL

logger = logging.getLogger(__name__)


def _env(name, default=None):
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


# --------------------------------------------------------------------------- #
# SQLAlchemy (dataflowdb)
# --------------------------------------------------------------------------- #
_engine = None
_tables = {}


def get_engine():
    """Return the pooled SQLAlchemy engine, creating it on first use."""
    global _engine
    if _engine is None:
        _engine = db.create_engine(
            URL.create(
                "mysql+pymysql",
                username=_env("DB_USER"),
                password=_env("DB_PASSWORD"),
                host=_env("DB_HOST"),
                port=int(_env("DB_PORT", "3306")),
                database=_env("DATAFLOW_DB_NAME"),
            ),
            pool_size=10,
            max_overflow=20,
            pool_recycle=1800,      # recycle before MariaDB wait_timeout
            pool_pre_ping=True,     # drop stale connections transparently
            isolation_level="READ COMMITTED",
        )
    return _engine


def get_table(name):
    """Reflect a table once and cache it (lazy, so import needs no DB)."""
    if name not in _tables:
        _tables[name] = db.Table(name, db.MetaData(), autoload_with=get_engine())
    return _tables[name]


@contextmanager
def dataflow_connection():
    """Yield a pooled connection; commit on success, roll back on error."""
    conn = get_engine().connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# mysql-connector (discoverydb)
# --------------------------------------------------------------------------- #
def discovery_db_name():
    return _env("DISCOVERY_DB_NAME")


@contextmanager
def discovery_connection():
    """Yield a mysql-connector connection, always closed afterwards.

    Replaces the copy-pasted ``try/except/finally: cnx.close()`` blocks that
    were prone to ``UnboundLocalError`` when ``connect()`` itself failed.
    """
    import mysql.connector

    cnx = mysql.connector.connect(
        user=_env("DB_USER"),
        password=_env("DB_PASSWORD"),
        host=_env("DB_HOST"),
        database=discovery_db_name(),
        raise_on_warnings=True,
    )
    try:
        yield cnx
        cnx.commit()
    finally:
        cnx.close()
