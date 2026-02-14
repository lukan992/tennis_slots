from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

import aiosqlite

from app.providers.base import Snapshot
from config import ALL_DAYS_MASK


@dataclass(slots=True)
class UserRecord:
    user_id: int
    chat_id: int
    is_active: bool
    days_mask: int
    notify_dates: list[str]
    created_at: str
    updated_at: str
    last_notified_at: str | None


class Storage:
    def __init__(self, db_path: Path) -> None:
        self._db_path = Path(db_path)
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    async def init(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                days_mask INTEGER NOT NULL DEFAULT 127,
                notify_dates_json TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_notified_at TEXT
            );

            CREATE TABLE IF NOT EXISTS snapshots (
                key TEXT PRIMARY KEY,
                data_json TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        await self._ensure_users_column("notify_dates_json", "TEXT")
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def upsert_user(self, user_id: int, chat_id: int, is_active: bool = True) -> None:
        conn = self._require_conn()
        async with self._lock:
            await conn.execute(
                """
                INSERT INTO users (user_id, chat_id, is_active, days_mask)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    chat_id = excluded.chat_id,
                    is_active = excluded.is_active,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (user_id, chat_id, 1 if is_active else 0, ALL_DAYS_MASK),
            )
            await conn.commit()

    async def set_user_active(self, user_id: int, is_active: bool) -> None:
        conn = self._require_conn()
        async with self._lock:
            await conn.execute(
                """
                UPDATE users
                SET is_active = ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (1 if is_active else 0, user_id),
            )
            await conn.commit()

    async def set_days_mask(self, user_id: int, days_mask: int) -> None:
        conn = self._require_conn()
        days_mask = days_mask & ALL_DAYS_MASK
        async with self._lock:
            await conn.execute(
                """
                UPDATE users
                SET days_mask = ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (days_mask, user_id),
            )
            await conn.commit()

    async def set_notify_dates(self, user_id: int, dates: list[str] | None) -> None:
        conn = self._require_conn()
        payload = json.dumps(sorted(set(dates)), ensure_ascii=False) if dates else None
        async with self._lock:
            await conn.execute(
                """
                UPDATE users
                SET notify_dates_json = ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (payload, user_id),
            )
            await conn.commit()

    async def set_last_notified_at(self, user_id: int) -> None:
        conn = self._require_conn()
        async with self._lock:
            await conn.execute(
                """
                UPDATE users
                SET last_notified_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (user_id,),
            )
            await conn.commit()

    async def get_user(self, user_id: int) -> UserRecord | None:
        conn = self._require_conn()
        async with self._lock:
            cursor = await conn.execute(
                """
                SELECT user_id, chat_id, is_active, days_mask, notify_dates_json, created_at, updated_at, last_notified_at
                FROM users
                WHERE user_id = ?
                """,
                (user_id,),
            )
            row = await cursor.fetchone()

        if row is None:
            return None
        return UserRecord(
            user_id=row["user_id"],
            chat_id=row["chat_id"],
            is_active=bool(row["is_active"]),
            days_mask=row["days_mask"],
            notify_dates=self._decode_notify_dates(row["notify_dates_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_notified_at=row["last_notified_at"],
        )

    async def list_active_users(self) -> list[UserRecord]:
        conn = self._require_conn()
        async with self._lock:
            cursor = await conn.execute(
                """
                SELECT user_id, chat_id, is_active, days_mask, notify_dates_json, created_at, updated_at, last_notified_at
                FROM users
                WHERE is_active = 1
                """
            )
            rows = await cursor.fetchall()

        return [
            UserRecord(
                user_id=row["user_id"],
                chat_id=row["chat_id"],
                is_active=bool(row["is_active"]),
                days_mask=row["days_mask"],
                notify_dates=self._decode_notify_dates(row["notify_dates_json"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                last_notified_at=row["last_notified_at"],
            )
            for row in rows
        ]

    async def get_snapshot(self, key: str) -> Snapshot | None:
        conn = self._require_conn()
        async with self._lock:
            cursor = await conn.execute(
                "SELECT data_json FROM snapshots WHERE key = ?",
                (key,),
            )
            row = await cursor.fetchone()
        if row is None:
            return None

        payload = json.loads(row["data_json"])
        snapshot: Snapshot = {}
        for date, courts in payload.items():
            snapshot[date] = {}
            for court, times in courts.items():
                snapshot[date][int(court)] = list(times)
        return snapshot

    async def get_snapshot_updated_at(self, key: str) -> str | None:
        conn = self._require_conn()
        async with self._lock:
            cursor = await conn.execute(
                "SELECT updated_at FROM snapshots WHERE key = ?",
                (key,),
            )
            row = await cursor.fetchone()
        return row["updated_at"] if row else None

    async def set_snapshot(self, key: str, snapshot: Snapshot) -> None:
        conn = self._require_conn()
        normalized: dict[str, dict[str, list[str]]] = {
            date: {str(court): times for court, times in courts.items()}
            for date, courts in snapshot.items()
        }
        payload = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
        async with self._lock:
            await conn.execute(
                """
                INSERT INTO snapshots (key, data_json, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET
                    data_json = excluded.data_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (key, payload),
            )
            await conn.commit()

    def _require_conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Storage is not initialized")
        return self._conn

    async def _ensure_users_column(self, column: str, ddl: str) -> None:
        conn = self._require_conn()
        cursor = await conn.execute("PRAGMA table_info(users)")
        rows = await cursor.fetchall()
        existing = {row["name"] for row in rows}
        if column not in existing:
            await conn.execute(f"ALTER TABLE users ADD COLUMN {column} {ddl}")

    @staticmethod
    def _decode_notify_dates(raw: str | None) -> list[str]:
        if not raw:
            return []
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError:
            return []
        if not isinstance(decoded, list):
            return []
        return [str(item) for item in decoded if isinstance(item, str)]
