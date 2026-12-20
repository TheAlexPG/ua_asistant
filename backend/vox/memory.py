"""Persistent memory (TZ §14). Local SQLite only; no raw audio or
screenshots are stored by default."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path


class Memory:
    def __init__(self, db_path: str | Path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path))
        self.db.execute("PRAGMA journal_mode=WAL")
        self._init()

    def _init(self) -> None:
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, text TEXT,
            created REAL, frame_ids TEXT, task_id TEXT);
        CREATE TABLE IF NOT EXISTS preferences(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS tasks(
            id TEXT PRIMARY KEY, goal TEXT, status TEXT, result TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS summaries(
            id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, created REAL);
        """)
        self.db.commit()

    def add_message(self, role: str, text: str, frame_ids: list[str] | None = None,
                    task_id: str | None = None) -> None:
        self.db.execute("INSERT INTO messages(role,text,created,frame_ids,task_id) VALUES(?,?,?,?,?)",
                        (role, text, time.time(), json.dumps(frame_ids or []), task_id))
        self.db.commit()

    def recent(self, n: int = 50) -> list[dict]:
        rows = self.db.execute(
            "SELECT role,text,created,frame_ids FROM messages ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [{"role": r[0], "text": r[1], "created": r[2],
                 "frame_ids": json.loads(r[3] or "[]")} for r in reversed(rows)]

    def set_preference(self, k: str, v: str) -> None:
        self.db.execute("INSERT INTO preferences(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
        self.db.commit()

    def get_preference(self, k: str, default: str | None = None) -> str | None:
        row = self.db.execute("SELECT v FROM preferences WHERE k=?", (k,)).fetchone()
        return row[0] if row else default

    def save_task(self, task_id: str, goal: str, status: str, result: dict | None) -> None:
        self.db.execute("INSERT OR REPLACE INTO tasks(id,goal,status,result,created) VALUES(?,?,?,?,?)",
                        (task_id, goal, status, json.dumps(result or {}, ensure_ascii=False), time.time()))
        self.db.commit()

    def clear(self) -> None:
        self.db.executescript("DELETE FROM messages; DELETE FROM summaries; DELETE FROM preferences;")
        self.db.commit()
