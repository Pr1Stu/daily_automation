from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

from daily_automation.config_manager import DEFAULT_NEWS_SOURCES

from .config import settings


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


class Storage:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or settings.database_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    display_name TEXT NOT NULL DEFAULT '',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    type TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    global_source INTEGER NOT NULL DEFAULT 1,
                    created_by_user_id INTEGER,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS user_subscriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    source_id INTEGER NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    keywords TEXT NOT NULL DEFAULT '[]',
                    categories TEXT NOT NULL DEFAULT '[]',
                    notify_channels TEXT NOT NULL DEFAULT '["email"]',
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, source_id)
                );
                CREATE TABLE IF NOT EXISTS daily_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    snapshot_date TEXT NOT NULL,
                    source_id INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    item_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE(snapshot_date, source_id)
                );
                CREATE TABLE IF NOT EXISTS daily_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    report_date TEXT NOT NULL,
                    title TEXT NOT NULL,
                    markdown TEXT NOT NULL,
                    html TEXT NOT NULL DEFAULT '',
                    summary_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'generated',
                    generated_at TEXT NOT NULL,
                    sent_at TEXT,
                    UNIQUE(user_id, report_date)
                );
                """
            )
        self.seed_default_sources()

    def seed_default_sources(self) -> None:
        with self.connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
            if count:
                return
            now = datetime.utcnow().isoformat()
            for source in DEFAULT_NEWS_SOURCES:
                conn.execute(
                    """
                    INSERT INTO sources (name, url, type, category, enabled, global_source, created_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        source.get("name", ""),
                        source.get("url", ""),
                        source.get("type", "rss"),
                        source.get("category", ""),
                        1 if source.get("enabled", True) else 0,
                        now,
                    ),
                )

    @staticmethod
    def user_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "email": row["email"],
            "display_name": row["display_name"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
        }

    @staticmethod
    def source_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "url": row["url"],
            "type": row["type"],
            "category": row["category"],
            "enabled": bool(row["enabled"]),
            "global_source": bool(row["global_source"]),
            "created_by_user_id": row["created_by_user_id"],
            "created_at": row["created_at"],
        }

    @staticmethod
    def subscription_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "source_id": row["source_id"],
            "enabled": bool(row["enabled"]),
            "keywords": _loads(row["keywords"], []),
            "categories": _loads(row["categories"], []),
            "notify_channels": _loads(row["notify_channels"], ["email"]),
            "created_at": row["created_at"],
        }

    def get_user_by_email(self, email: str) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM users WHERE email = ?", (email.lower(),)).fetchone()

    def get_user_by_id(self, user_id: int) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    def create_user(self, email: str, password_hash: str, display_name: str = "") -> dict[str, Any]:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO users (email, password_hash, display_name, created_at) VALUES (?, ?, ?, ?)",
                (email.lower(), password_hash, display_name, datetime.utcnow().isoformat()),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            assert row is not None
            return self.user_dict(row)

    def update_user(self, user_id: int, display_name: str | None = None) -> dict[str, Any] | None:
        with self.connect() as conn:
            if display_name is not None:
                conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (display_name, user_id))
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self.user_dict(row) if row else None

    def list_sources(self, include_disabled: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM sources"
        params: tuple[Any, ...] = ()
        if not include_disabled:
            query += " WHERE enabled = ?"
            params = (1,)
        query += " ORDER BY id"
        with self.connect() as conn:
            return [self.source_dict(row) for row in conn.execute(query, params).fetchall()]

    def create_source(self, data: dict[str, Any], user_id: int | None = None) -> dict[str, Any]:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO sources (name, url, type, category, enabled, global_source, created_by_user_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["name"],
                    data["url"],
                    data.get("type", "rss"),
                    data.get("category", ""),
                    1 if data.get("enabled", True) else 0,
                    0 if user_id else 1,
                    user_id,
                    datetime.utcnow().isoformat(),
                ),
            )
            row = conn.execute("SELECT * FROM sources WHERE id = ?", (cur.lastrowid,)).fetchone()
            assert row is not None
            return self.source_dict(row)

    def update_source(self, source_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        allowed = ["name", "url", "type", "category", "enabled"]
        updates = [(key, data[key]) for key in allowed if key in data and data[key] is not None]
        with self.connect() as conn:
            for key, value in updates:
                if key == "enabled":
                    value = 1 if value else 0
                conn.execute(f"UPDATE sources SET {key} = ? WHERE id = ?", (value, source_id))
            row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
            return self.source_dict(row) if row else None

    def list_subscriptions(self, user_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM user_subscriptions WHERE user_id = ? ORDER BY id",
                (user_id,),
            ).fetchall()
            return [self.subscription_dict(row) for row in rows]

    def create_subscription(self, user_id: int, data: dict[str, Any]) -> dict[str, Any]:
        with self.connect() as conn:
            source = conn.execute("SELECT id FROM sources WHERE id = ?", (data["source_id"],)).fetchone()
            if source is None:
                raise KeyError("source_not_found")
            cur = conn.execute(
                """
                INSERT INTO user_subscriptions
                  (user_id, source_id, enabled, keywords, categories, notify_channels, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    data["source_id"],
                    1 if data.get("enabled", True) else 0,
                    _json(data.get("keywords", [])),
                    _json(data.get("categories", [])),
                    _json(data.get("notify_channels", ["email"])),
                    datetime.utcnow().isoformat(),
                ),
            )
            row = conn.execute("SELECT * FROM user_subscriptions WHERE id = ?", (cur.lastrowid,)).fetchone()
            assert row is not None
            return self.subscription_dict(row)

    def update_subscription(self, user_id: int, subscription_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM user_subscriptions WHERE id = ? AND user_id = ?",
                (subscription_id, user_id),
            ).fetchone()
            if row is None:
                return None
            if "enabled" in data and data["enabled"] is not None:
                conn.execute("UPDATE user_subscriptions SET enabled = ? WHERE id = ?", (1 if data["enabled"] else 0, subscription_id))
            for key in ("keywords", "categories", "notify_channels"):
                if key in data and data[key] is not None:
                    conn.execute(f"UPDATE user_subscriptions SET {key} = ? WHERE id = ?", (_json(data[key]), subscription_id))
            row = conn.execute("SELECT * FROM user_subscriptions WHERE id = ?", (subscription_id,)).fetchone()
            return self.subscription_dict(row) if row else None

    def delete_subscription(self, user_id: int, subscription_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM user_subscriptions WHERE id = ? AND user_id = ?", (subscription_id, user_id))
            return cur.rowcount > 0

    def upsert_report(self, user_id: int, report_date: date, title: str, markdown: str, summary: dict[str, Any]) -> dict[str, Any]:
        generated_at = datetime.utcnow().isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_reports (user_id, report_date, title, markdown, summary_json, generated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, report_date)
                DO UPDATE SET title=excluded.title, markdown=excluded.markdown,
                  summary_json=excluded.summary_json, status='generated', generated_at=excluded.generated_at
                """,
                (user_id, report_date.isoformat(), title, markdown, _json(summary), generated_at),
            )
            row = conn.execute(
                "SELECT * FROM daily_reports WHERE user_id = ? AND report_date = ?",
                (user_id, report_date.isoformat()),
            ).fetchone()
            assert row is not None
            return self.report_dict(row)

    def get_report(self, user_id: int, report_date: date) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM daily_reports WHERE user_id = ? AND report_date = ?",
                (user_id, report_date.isoformat()),
            ).fetchone()
            return self.report_dict(row) if row else None

    @staticmethod
    def report_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "report_date": row["report_date"],
            "title": row["title"],
            "markdown": row["markdown"],
            "html": row["html"],
            "summary": _loads(row["summary_json"], {}),
            "status": row["status"],
            "generated_at": row["generated_at"],
            "sent_at": row["sent_at"],
        }


storage = Storage()

