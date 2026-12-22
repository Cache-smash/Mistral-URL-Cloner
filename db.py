from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "clone_history.sqlite3"


class SQLiteStore:
    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS clone_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    source_url TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sku_sequence (
                    brand TEXT NOT NULL,
                    mpn TEXT NOT NULL,
                    next_index INTEGER NOT NULL,
                    PRIMARY KEY (brand, mpn)
                );
                CREATE TABLE IF NOT EXISTS cloudinary_retry_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    brand TEXT NOT NULL,
                    mpn TEXT NOT NULL,
                    image_index INTEGER NOT NULL,
                    source_url TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                """
            )
            self.conn.commit()

    def save_history(self, source_url: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO clone_history (source_url, payload) VALUES (?, ?)",
                (source_url, json.dumps(payload, ensure_ascii=False)),
            )
            self.conn.commit()

    def list_history(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT id, created_at, source_url, payload FROM clone_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def next_sku_index(self, brand: str, mpn: str) -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT next_index FROM sku_sequence WHERE brand = ? AND mpn = ?",
                (brand, mpn),
            ).fetchone()
            if row is None:
                self.conn.execute(
                    "INSERT INTO sku_sequence (brand, mpn, next_index) VALUES (?, ?, 2)",
                    (brand, mpn),
                )
                value = 1
            else:
                value = int(row["next_index"])
                self.conn.execute(
                    "UPDATE sku_sequence SET next_index = ? WHERE brand = ? AND mpn = ?",
                    (value + 1, brand, mpn),
                )
            self.conn.commit()
        return value

    def enqueue_cloudinary_retry(self, brand: str, mpn: str, image_index: int, source_url: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO cloudinary_retry_queue (brand, mpn, image_index, source_url, payload)
                VALUES (?, ?, ?, ?, ?)
                """,
                (brand, mpn, image_index, source_url, json.dumps(payload, ensure_ascii=False)),
            )
            self.conn.commit()

    def close(self) -> None:
        with self._lock:
            self.conn.close()


store = SQLiteStore()
