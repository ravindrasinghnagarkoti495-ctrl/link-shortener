"""A tiny async database layer with two backends.

``LinkStore`` only needs three things: run a statement, fetch one row, fetch all rows.
Both backends offer exactly that, so the same code runs on:

- ``SqliteDB``: a local SQLite file (Docker / uvicorn / tests)
- ``D1DB``: Cloudflare D1 when running as a Python Worker

Rows always come back as plain dicts.
"""

import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA_FILE = Path(__file__).resolve().parents[2] / "migrations" / "0001_init.sql"

Row = Dict[str, Any]


class Duplicate(Exception):
    """A row with that primary key already exists."""


class SqliteDB:
    def __init__(self, path: str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        if path != ":memory:":
            # lets a redirect read while another request is writing a click
            self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA_FILE.read_text())
        # one connection shared by FastAPI's threads, so access goes through a lock
        self._lock = threading.Lock()

    async def run(self, sql: str, *params: Any) -> None:
        try:
            with self._lock:
                self.conn.execute(sql, params)
        except sqlite3.IntegrityError as exc:
            if "UNIQUE" in str(exc):
                raise Duplicate(str(exc)) from exc
            raise

    async def one(self, sql: str, *params: Any) -> Optional[Row]:
        with self._lock:
            row = self.conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    async def all(self, sql: str, *params: Any) -> List[Row]:
        with self._lock:
            rows = self.conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def _to_dict(row: Any) -> Row:
    # D1 rows arrive as a JS object wrapped for Python; turn them into a normal dict
    try:
        return dict(row)
    except TypeError:
        return row.to_py()


class D1DB:
    def __init__(self, binding: Any) -> None:
        self.binding = binding

    def _statement(self, sql: str, params: tuple) -> Any:
        stmt = self.binding.prepare(sql)
        return stmt.bind(*params) if params else stmt

    async def run(self, sql: str, *params: Any) -> None:
        try:
            await self._statement(sql, params).run()
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise Duplicate(str(exc)) from exc
            raise

    async def one(self, sql: str, *params: Any) -> Optional[Row]:
        row = await self._statement(sql, params).first()
        return _to_dict(row) if row is not None else None

    async def all(self, sql: str, *params: Any) -> List[Row]:
        result = await self._statement(sql, params).all()
        return [_to_dict(r) for r in result.results]
