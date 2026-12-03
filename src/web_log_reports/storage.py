"""Persist parsed access records and select them by time in SQLite."""

import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from web_log_reports.parser import LogRecord


def utc_text(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


class SQLiteLogRepository:
    def __init__(self, database: str | Path):
        self._connection = sqlite3.connect(database, check_same_thread=False)
        self._lock = Lock()
        self._connection.executescript("""
            CREATE TABLE IF NOT EXISTS access_logs (
                id INTEGER PRIMARY KEY,
                ip TEXT NOT NULL,
                logged_at TEXT NOT NULL,
                method TEXT NOT NULL,
                path TEXT NOT NULL,
                status INTEGER NOT NULL,
                size INTEGER NOT NULL,
                delivery_key TEXT UNIQUE
            );
            CREATE INDEX IF NOT EXISTS access_logs_logged_at ON access_logs (logged_at);
        """)

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def save(self, records: Iterable[tuple[LogRecord, str | None]]) -> int:
        rows = (
            (
                record.ip,
                utc_text(record.timestamp),
                record.method,
                record.path,
                record.status,
                record.size,
                key,
            )
            for record, key in records
        )
        with self._lock, self._connection:
            cursor = self._connection.executemany(
                """
                INSERT INTO access_logs (ip, logged_at, method, path, status, size, delivery_key)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(delivery_key) DO NOTHING
                """,
                rows,
            )
            return cursor.rowcount

    def bounds(self) -> tuple[datetime | None, datetime | None]:
        with self._lock:
            start, end = self._connection.execute(
                "SELECT MIN(logged_at), MAX(logged_at) FROM access_logs"
            ).fetchone()
        if start is None:
            return None, None
        return datetime.fromisoformat(start), datetime.fromisoformat(end)

    def select(self, start: datetime | None, end: datetime | None) -> list[LogRecord]:
        conditions = []
        parameters = []
        if start is not None:
            conditions.append("logged_at >= ?")
            parameters.append(utc_text(start))
        if end is not None:
            conditions.append("logged_at <= ?")
            parameters.append(utc_text(end))

        query = "SELECT ip, logged_at, method, path, status, size FROM access_logs"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        with self._lock:
            rows = self._connection.execute(query, parameters).fetchall()
        return [
            LogRecord(ip, datetime.fromisoformat(logged_at), method, path, status, size)
            for ip, logged_at, method, path, status, size in rows
        ]
