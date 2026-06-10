import sqlite3
import time

import config

_db = sqlite3.connect(config.DB_PATH, check_same_thread=False)
_db.row_factory = sqlite3.Row
_db.execute("PRAGMA journal_mode=WAL")

_db.executescript("""
CREATE TABLE IF NOT EXISTS units (
  callsign    TEXT PRIMARY KEY,
  discord_id  TEXT,
  roblox_name TEXT,
  status      TEXT NOT NULL DEFAULT '10-7',
  updated_at  INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS calls (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  description TEXT NOT NULL,
  location    TEXT,
  priority    INTEGER NOT NULL DEFAULT 3,
  status      TEXT NOT NULL DEFAULT 'open',
  created_at  INTEGER NOT NULL DEFAULT (unixepoch()),
  closed_at   INTEGER
);
CREATE TABLE IF NOT EXISTS call_units (
  call_id  INTEGER NOT NULL,
  callsign TEXT NOT NULL,
  PRIMARY KEY (call_id, callsign)
);
CREATE TABLE IF NOT EXISTS bolos (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  description TEXT NOT NULL,
  active      INTEGER NOT NULL DEFAULT 1,
  created_at  INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS event_log (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  kind       TEXT NOT NULL,
  detail     TEXT NOT NULL,
  created_at INTEGER NOT NULL DEFAULT (unixepoch())
);
""")
_db.commit()


def log_event(kind: str, detail: str) -> None:
    _db.execute("INSERT INTO event_log (kind, detail) VALUES (?, ?)", (kind, detail))
    _db.commit()


def upsert_unit(callsign: str, **fields):
    _db.execute("INSERT OR IGNORE INTO units (callsign) VALUES (?)", (callsign,))
    for k, v in fields.items():
        if k not in ("discord_id", "roblox_name", "status"):
            continue
        _db.execute(f"UPDATE units SET {k} = ?, updated_at = ? WHERE callsign = ?",
                    (v, int(time.time()), callsign))
    _db.commit()
    return get_unit(callsign)


def get_unit(callsign: str):
    return _db.execute("SELECT * FROM units WHERE callsign = ?", (callsign,)).fetchone()


def get_unit_by_discord(discord_id: str):
    return _db.execute("SELECT * FROM units WHERE discord_id = ?", (str(discord_id),)).fetchone()


def get_unit_by_roblox(name: str):
    return _db.execute("SELECT * FROM units WHERE roblox_name = ? COLLATE NOCASE", (name,)).fetchone()


def list_units():
    return _db.execute("SELECT * FROM units ORDER BY callsign").fetchall()


def create_call(description: str, location, priority: int = 3) -> int:
    cur = _db.execute("INSERT INTO calls (description, location, priority) VALUES (?, ?, ?)",
                      (description, location, priority))
    _db.commit()
    return cur.lastrowid


def get_call(call_id: int):
    return _db.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()


def open_calls():
    return _db.execute("SELECT * FROM calls WHERE status = 'open' ORDER BY priority, id").fetchall()


def close_call(call_id: int) -> bool:
    cur = _db.execute(
        "UPDATE calls SET status = 'closed', closed_at = ? WHERE id = ? AND status = 'open'",
        (int(time.time()), call_id))
    _db.commit()
    return cur.rowcount > 0


def attach_unit(call_id: int, callsign: str) -> None:
    _db.execute("INSERT OR IGNORE INTO call_units (call_id, callsign) VALUES (?, ?)", (call_id, callsign))
    _db.commit()


def call_units(call_id: int):
    return [r["callsign"] for r in
            _db.execute("SELECT callsign FROM call_units WHERE call_id = ?", (call_id,)).fetchall()]


def add_bolo(description: str) -> int:
    cur = _db.execute("INSERT INTO bolos (description) VALUES (?)", (description,))
    _db.commit()
    return cur.lastrowid


def active_bolos():
    return _db.execute("SELECT * FROM bolos WHERE active = 1 ORDER BY id DESC").fetchall()
