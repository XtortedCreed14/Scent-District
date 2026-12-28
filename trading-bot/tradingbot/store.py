"""SQLite storage. State and trades are saved together, so a crash cannot leave them disagreeing."""
import json
import os
import sqlite3
from pathlib import Path


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS trades (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, time REAL, kind TEXT, message TEXT);
            CREATE TABLE IF NOT EXISTS equity (time INTEGER PRIMARY KEY, value REAL);""")

    def load(self):
        row = self.db.execute("SELECT data FROM state").fetchone()
        return json.loads(row[0]) if row else None

    def save(self, state, trade=None):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT INTO state VALUES (1, ?) ON CONFLICT (id) DO UPDATE SET data = excluded.data", (json.dumps(state),))
            if trade:
                self.db.execute("INSERT INTO trades (data) VALUES (?)", (json.dumps(trade),))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def trades(self):
        return [json.loads(r[0]) for r in self.db.execute("SELECT data FROM trades ORDER BY id")]

    def add_event(self, time, kind, message):
        self.db.execute("INSERT INTO events (time, kind, message) VALUES (?, ?, ?)", (time, kind, message))

    def events(self, n=50):
        return [dict(r) for r in self.db.execute("SELECT time, kind, message FROM events ORDER BY id DESC LIMIT ?", (n,))]

    def add_equity(self, time, value):
        """One point per 15 minutes."""
        self.db.execute("INSERT INTO equity VALUES (?, ?) ON CONFLICT (time) DO UPDATE SET value = excluded.value", (int(time // 900 * 900), value))

    def equity(self, points=500):
        rows = [tuple(r) for r in self.db.execute("SELECT time, value FROM equity ORDER BY time")]
        step = max(1, len(rows) // points)
        return rows[::-step][::-1]


class SingleInstance:
    """Two bots on one account would double every trade."""
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.file = open(path, "a+")
        try:
            if os.name == "nt":
                import msvcrt
                self.file.seek(0)
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("The bot is already running with this data folder") from None
