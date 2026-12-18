"""DshOS Server · 数据库模块：线程安全 SQLite 封装 + KV 存储 + 通用 CRUD。"""
import os
import json
import sqlite3
import threading
import time


class Database:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._local = threading.local()
        self._init()

    def conn(self):
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = c
        return c

    def _init(self):
        c = self.conn()
        c.executescript("""
        CREATE TABLE IF NOT EXISTS kv (
            key TEXT PRIMARY KEY, value TEXT NOT NULL, updated REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            created REAL NOT NULL,
            last_login REAL
        );
        CREATE TABLE IF NOT EXISTS metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL, cpu REAL, mem REAL, disk REAL, net_rx INTEGER, net_tx INTEGER
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL, kind TEXT, message TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics(ts);
        CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
        """)
        c.commit()

    def execute(self, sql, params=()):
        c = self.conn()
        cur = c.execute(sql, params)
        c.commit()
        return cur

    def query(self, sql, params=()):
        return [dict(r) for r in self.conn().execute(sql, params).fetchall()]

    def one(self, sql, params=()):
        r = self.conn().execute(sql, params).fetchone()
        return dict(r) if r else None

    # ---- KV ----
    def kv_set(self, key, value):
        self.execute("INSERT OR REPLACE INTO kv(key,value,updated) VALUES(?,?,?)",
                     (key, json.dumps(value, ensure_ascii=False), time.time()))

    def kv_get(self, key, default=None):
        r = self.one("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(r["value"]) if r else default

    def kv_del(self, key):
        self.execute("DELETE FROM kv WHERE key=?", (key,))

    def kv_all(self):
        return {r["key"]: json.loads(r["value"]) for r in self.query("SELECT key,value FROM kv")}

    # ---- metrics / events ----
    def add_metric(self, cpu, mem, disk, net_rx, net_tx):
        self.execute("INSERT INTO metrics(ts,cpu,mem,disk,net_rx,net_tx) VALUES(?,?,?,?,?,?)",
                     (time.time(), cpu, mem, disk, net_rx, net_tx))

    def metrics(self, limit=60):
        return self.query("SELECT * FROM metrics ORDER BY ts DESC LIMIT ?", (limit,))

    def event(self, kind, message):
        self.execute("INSERT INTO events(ts,kind,message) VALUES(?,?,?)",
                     (time.time(), kind, str(message)))

    def events(self, limit=100):
        return self.query("SELECT * FROM events ORDER BY ts DESC LIMIT ?", (limit,))

    def vacuum(self):
        self.conn().execute("VACUUM")

    def stats(self):
        c = self.conn()
        return {
            "kv": c.execute("SELECT COUNT(*) FROM kv").fetchone()[0],
            "users": c.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "metrics": c.execute("SELECT COUNT(*) FROM metrics").fetchone()[0],
            "events": c.execute("SELECT COUNT(*) FROM events").fetchone()[0],
            "size_bytes": os.path.getsize(self.path) if os.path.exists(self.path) else 0,
        }
