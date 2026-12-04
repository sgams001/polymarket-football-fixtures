import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import config


def _conn():
    path = Path(config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS trade_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            match_key TEXT NOT NULL,
            line TEXT NOT NULL,
            token_id TEXT NOT NULL,
            price REAL,
            amount REAL NOT NULL,
            dry_run INTEGER NOT NULL,
            status TEXT,
            response TEXT
        )
        """
    )
    return conn


def record(match_key: str, line: str, token_id: str, price, amount: float, result: dict) -> int:
    conn = _conn()
    try:
        resp = result.get("response")
        status = (resp or {}).get("status") or ("dry_run" if result.get("dry_run") else "unknown")
        cur = conn.execute(
            "INSERT INTO trade_orders (created_at, match_key, line, token_id, price, amount, dry_run, status, response)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (
                datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                match_key,
                line,
                token_id,
                price,
                amount,
                1 if result.get("dry_run") else 0,
                status,
                json.dumps(result, ensure_ascii=False),
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def recent(limit: int = 20):
    conn = _conn()
    try:
        rows = conn.execute(
            "SELECT id, created_at, match_key, line, price, amount, dry_run, status FROM trade_orders"
            " ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {
                "id": r[0],
                "created_at": r[1],
                "match": r[2],
                "line": r[3],
                "price": r[4],
                "amount": r[5],
                "dry_run": bool(r[6]),
                "status": r[7],
            }
            for r in rows
        ]
    finally:
        conn.close()
