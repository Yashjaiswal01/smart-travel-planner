"""SQLite storage. Plans and estimates are kept as JSON."""
import json
import sqlite3

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL, traits TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS trips (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  destination TEXT NOT NULL, params TEXT NOT NULL, plan TEXT NOT NULL,
  base TEXT NOT NULL, estimate TEXT NOT NULL, actual TEXT, rejected TEXT NOT NULL DEFAULT '[]',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS trips_user ON trips(user_id);
"""
JSON_FIELDS = ("params", "plan", "base", "estimate", "actual", "rejected")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def init_app(app):
    with sqlite3.connect(app.config["DATABASE"]) as con:
        con.executescript(SCHEMA)
    con.close()

    @app.teardown_appcontext
    def close(_):
        db = g.pop("db", None)
        if db:
            db.close()


def _trip(row):
    t = dict(row)
    for f in JSON_FIELDS:
        t[f] = json.loads(t[f]) if t[f] else None
    return t


def trips_of(user_id):
    rows = get_db().execute("SELECT * FROM trips WHERE user_id=? ORDER BY id DESC", (user_id,))
    return [_trip(r) for r in rows]


def trip_of(trip_id, user_id):
    """Always filtered by owner, so one user can never open another's trip."""
    row = get_db().execute("SELECT * FROM trips WHERE id=? AND user_id=?", (trip_id, user_id)).fetchone()
    return _trip(row) if row else None


def update_trip(trip_id, user_id, **fields):
    assert set(fields) <= set(JSON_FIELDS)
    sets = ", ".join(f"{k}=?" for k in fields)
    get_db().execute(f"UPDATE trips SET {sets} WHERE id=? AND user_id=?",
                     (*[json.dumps(v) for v in fields.values()], trip_id, user_id))
    get_db().commit()
