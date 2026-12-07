"""One shared connection pool, opened on first use, so pages without data never need a database.
Always pass values as parameters (%s); never build SQL from user input."""
import os
from contextlib import contextmanager
from threading import Lock

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_pool = None
_lock = Lock()


def _get_pool():
    global _pool
    with _lock:
        if _pool is None:
            _pool = ConnectionPool(
                os.environ.get("DATABASE_URL", "postgres://postgres:postgres@localhost:5432/app"),
                kwargs={"row_factory": dict_row, "client_encoding": "utf8"},
                check=ConnectionPool.check_connection,  # replace connections lost in a database restart
                timeout=5,
                open=True,
            )
    return _pool


def query(sql, params=None):
    """Runs one statement and returns its rows as dicts."""
    with _get_pool().connection() as connection:
        cursor = connection.execute(sql, params)
        return cursor.fetchall() if cursor.description else []


@contextmanager
def transaction():
    """Several statements that succeed or fail together: with transaction() as db: db.execute(...)"""
    with _get_pool().connection() as connection, connection.transaction():
        yield connection
