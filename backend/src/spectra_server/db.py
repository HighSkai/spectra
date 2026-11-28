"""SQLite storage: devices, ESPresense nodes, and 24 h+ of signal, position, activity and events.

One connection, used only from the event loop thread. Writes are small and batched by the history
task, so they never hold the loop for long. WAL mode lets a backup or `sqlite3` shell read alongside.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA: tuple[str, ...] = (
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    """
    CREATE TABLE devices (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('wifi', 'ble')),
        mac TEXT,
        ip TEXT,
        name TEXT,
        vendor TEXT,
        model TEXT,
        category TEXT,
        identity TEXT NOT NULL DEFAULT 'identified' CHECK (identity IN ('identified', 'fingerprint', 'private')),
        owner TEXT NOT NULL DEFAULT 'unknown' CHECK (owner IN ('mine', 'guest', 'unknown')),
        hidden INTEGER NOT NULL DEFAULT 0,
        blocked INTEGER NOT NULL DEFAULT 0,
        link_id TEXT,
        pin_x REAL, pin_y REAL, pin_z REAL, pin_floor INTEGER,
        room_hint TEXT,
        notes TEXT NOT NULL DEFAULT '',
        meta TEXT NOT NULL DEFAULT '{}',
        first_seen REAL NOT NULL,
        last_seen REAL NOT NULL
    )
    """,
    "CREATE INDEX idx_devices_mac ON devices(mac)",
    """
    CREATE TABLE nodes (
        id TEXT PRIMARY KEY,
        name TEXT,
        x REAL, y REAL, z REAL, floor INTEGER,
        rssi_offset REAL NOT NULL DEFAULT 0,
        exponent REAL,
        meta TEXT NOT NULL DEFAULT '{}',
        first_seen REAL NOT NULL,
        last_seen REAL NOT NULL
    )
    """,
    # 10 s buckets of filtered RSSI per device and node: the details panel's signal graph.
    """
    CREATE TABLE signal (
        device_id TEXT NOT NULL, node TEXT NOT NULL, ts INTEGER NOT NULL,
        rssi REAL NOT NULL, rssi_min REAL NOT NULL, rssi_max REAL NOT NULL, n INTEGER NOT NULL,
        PRIMARY KEY (device_id, node, ts)
    ) WITHOUT ROWID
    """,
    "CREATE INDEX idx_signal_ts ON signal(ts)",
    # A row whenever a device moved 25 cm or changed method, and once a minute while online: the timeline.
    """
    CREATE TABLE positions (
        device_id TEXT NOT NULL, ts REAL NOT NULL,
        x REAL NOT NULL, y REAL NOT NULL, z REAL NOT NULL, floor INTEGER,
        room TEXT, accuracy REAL, method TEXT NOT NULL,
        PRIMARY KEY (device_id, ts)
    ) WITHOUT ROWID
    """,
    "CREATE INDEX idx_positions_ts ON positions(ts)",
    # Per-minute activity score (0..1): DNS queries from Sinkhole, or passive chatter.
    """
    CREATE TABLE activity (
        device_id TEXT NOT NULL, ts INTEGER NOT NULL, score REAL NOT NULL, count INTEGER NOT NULL,
        PRIMARY KEY (device_id, ts)
    ) WITHOUT ROWID
    """,
    "CREATE INDEX idx_activity_ts ON activity(ts)",
    """
    CREATE TABLE events (
        id INTEGER PRIMARY KEY,
        ts REAL NOT NULL,
        device_id TEXT,
        type TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '{}'
    )
    """,
    "CREATE INDEX idx_events_ts ON events(ts)",
    "CREATE INDEX idx_events_device ON events(device_id, ts)",
    # Distance/RSSI pairs from pinned BLE devices, used to fit each node's path loss.
    """
    CREATE TABLE calibration (
        node TEXT NOT NULL, device_id TEXT NOT NULL, ts INTEGER NOT NULL,
        distance REAL NOT NULL, rssi REAL NOT NULL,
        PRIMARY KEY (node, device_id, ts)
    ) WITHOUT ROWID
    """,
)

DEVICE_COLUMNS = (
    "id", "kind", "mac", "ip", "name", "vendor", "model", "category", "identity", "owner", "hidden",
    "blocked", "link_id", "pin_x", "pin_y", "pin_z", "pin_floor", "room_hint", "notes", "meta",
    "first_seen", "last_seen",
)
NODE_COLUMNS = ("id", "name", "x", "y", "z", "floor", "rssi_offset", "exponent", "meta", "first_seen", "last_seen")


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def tx(self):
        self.conn.execute("BEGIN")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")

    def _migrate(self) -> None:
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"database {self.path} is from a newer Spectra (schema {version})")
        if version == 0:
            with self.tx() as c:
                for stmt in SCHEMA:
                    c.execute(stmt)
                c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    # meta -----------------------------------------------------------------------------------

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          (key, value))

    # devices and nodes ----------------------------------------------------------------------

    def load_devices(self) -> list[dict]:
        rows = self.conn.execute(f"SELECT {', '.join(DEVICE_COLUMNS)} FROM devices").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["meta"] = json.loads(d["meta"] or "{}")
            out.append(d)
        return out

    def save_devices(self, rows: Iterable[dict]) -> None:
        cols = ", ".join(DEVICE_COLUMNS)
        marks = ", ".join("?" for _ in DEVICE_COLUMNS)
        updates = ", ".join(f"{c}=excluded.{c}" for c in DEVICE_COLUMNS if c != "id")
        sql = f"INSERT INTO devices({cols}) VALUES({marks}) ON CONFLICT(id) DO UPDATE SET {updates}"
        with self.tx() as c:
            c.executemany(sql, [_row(r, DEVICE_COLUMNS) for r in rows])

    def delete_device(self, device_id: str) -> None:
        with self.tx() as c:
            for table in ("devices",):
                c.execute(f"DELETE FROM {table} WHERE id=?", (device_id,))
            for table in ("signal", "positions", "activity", "events", "calibration"):
                c.execute(f"DELETE FROM {table} WHERE device_id=?", (device_id,))

    def load_nodes(self) -> list[dict]:
        rows = self.conn.execute(f"SELECT {', '.join(NODE_COLUMNS)} FROM nodes").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["meta"] = json.loads(d["meta"] or "{}")
            out.append(d)
        return out

    def save_nodes(self, rows: Iterable[dict]) -> None:
        cols = ", ".join(NODE_COLUMNS)
        marks = ", ".join("?" for _ in NODE_COLUMNS)
        updates = ", ".join(f"{c}=excluded.{c}" for c in NODE_COLUMNS if c != "id")
        sql = f"INSERT INTO nodes({cols}) VALUES({marks}) ON CONFLICT(id) DO UPDATE SET {updates}"
        with self.tx() as c:
            c.executemany(sql, [_row(r, NODE_COLUMNS) for r in rows])

    def delete_node(self, node_id: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM nodes WHERE id=?", (node_id,))
            c.execute("DELETE FROM signal WHERE node=?", (node_id,))
            c.execute("DELETE FROM calibration WHERE node=?", (node_id,))

    # history --------------------------------------------------------------------------------

    def add_signal(self, rows: Sequence[tuple]) -> None:
        """rows: (device_id, node, ts, rssi, rssi_min, rssi_max, n)"""
        if rows:
            with self.tx() as c:
                c.executemany("INSERT OR REPLACE INTO signal VALUES (?, ?, ?, ?, ?, ?, ?)", rows)

    def add_positions(self, rows: Sequence[tuple]) -> None:
        """rows: (device_id, ts, x, y, z, floor, room, accuracy, method)"""
        if rows:
            with self.tx() as c:
                c.executemany("INSERT OR REPLACE INTO positions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)

    def add_activity(self, rows: Sequence[tuple]) -> None:
        """rows: (device_id, ts, score, count)"""
        if rows:
            with self.tx() as c:
                c.executemany("INSERT OR REPLACE INTO activity VALUES (?, ?, ?, ?)", rows)

    def add_calibration(self, rows: Sequence[tuple]) -> None:
        """rows: (node, device_id, ts, distance, rssi)"""
        if rows:
            with self.tx() as c:
                c.executemany("INSERT OR REPLACE INTO calibration VALUES (?, ?, ?, ?, ?)", rows)

    def add_event(self, ts: float, device_id: str | None, type_: str, detail: dict | None = None) -> int:
        cur = self.conn.execute("INSERT INTO events(ts, device_id, type, detail) VALUES (?, ?, ?, ?)",
                                (ts, device_id, type_, json.dumps(detail or {})))
        return int(cur.lastrowid)

    def events(self, since: float, until: float, device_id: str | None = None, limit: int = 2000) -> list[dict]:
        sql = "SELECT id, ts, device_id, type, detail FROM events WHERE ts >= ? AND ts <= ?"
        args: list = [since, until]
        if device_id:
            sql += " AND device_id = ?"
            args.append(device_id)
        sql += " ORDER BY ts DESC LIMIT ?"
        args.append(limit)
        rows = self.conn.execute(sql, args).fetchall()
        return [{"id": r["id"], "ts": r["ts"], "device": r["device_id"], "type": r["type"],
                 "detail": json.loads(r["detail"])} for r in reversed(rows)]

    def signal(self, device_id: str, since: float) -> list[tuple]:
        return [tuple(r) for r in self.conn.execute(
            "SELECT node, ts, rssi, rssi_min, rssi_max FROM signal WHERE device_id=? AND ts>=? ORDER BY ts",
            (device_id, int(since)))]

    def positions(self, since: float, until: float, device_id: str | None = None) -> list[tuple]:
        sql = "SELECT device_id, ts, x, y, z, floor, room, accuracy, method FROM positions WHERE ts>=? AND ts<=?"
        args: list = [since, until]
        if device_id:
            sql += " AND device_id=?"
            args.append(device_id)
        return [tuple(r) for r in self.conn.execute(sql + " ORDER BY device_id, ts", args)]

    def activity(self, device_id: str, since: float) -> list[tuple]:
        return [tuple(r) for r in self.conn.execute(
            "SELECT ts, score, count FROM activity WHERE device_id=? AND ts>=? ORDER BY ts", (device_id, int(since)))]

    def calibration(self, node: str, since: float) -> list[tuple]:
        return [tuple(r) for r in self.conn.execute(
            "SELECT device_id, distance, rssi FROM calibration WHERE node=? AND ts>=?", (node, int(since)))]

    def prune(self, before_unclaimed: float, before_mine: float, unclaimed_ids: Sequence[str]) -> int:
        """Drop history older than the retention window: short for devices nobody claimed, longer for yours."""
        removed = 0
        with self.tx() as c:
            for table, col in (("signal", "ts"), ("positions", "ts"), ("activity", "ts"), ("calibration", "ts")):
                removed += c.execute(f"DELETE FROM {table} WHERE {col} < ?", (before_mine,)).rowcount
            removed += c.execute("DELETE FROM events WHERE ts < ?", (before_mine,)).rowcount
            for chunk in _chunks(list(unclaimed_ids), 400):
                marks = ",".join("?" for _ in chunk)
                for table in ("signal", "positions", "activity"):
                    removed += c.execute(f"DELETE FROM {table} WHERE ts < ? AND device_id IN ({marks})",
                                         (before_unclaimed, *chunk)).rowcount
        return removed


def _row(d: dict, cols: Sequence[str]) -> tuple:
    out = []
    for c in cols:
        v = d.get(c)
        if c == "meta":
            v = json.dumps(v or {}, separators=(",", ":"))
        elif isinstance(v, bool):
            v = int(v)
        out.append(v)
    return tuple(out)


def _chunks(items: list, n: int):
    for i in range(0, len(items), n):
        yield items[i:i + n]
