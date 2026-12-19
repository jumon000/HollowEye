"""Postgres + pgvector backend (DATABASE_URL). Same public API as the SQLite Store: every query in store.py runs here
through a thin dialect adapter, and the two Postgres-specific parts are overridden:
  - semantic_search  -> pgvector cosine distance ordered by the HNSW index (search by meaning)
  - explain          -> EXPLAIN on Postgres
Strings are sent as 'unknown' so Postgres types them from the column (jsonb, vector, text); jsonb comes back as text so
the shared code's json.loads keeps working."""
from __future__ import annotations
import json
import re
import threading
from pathlib import Path
from typing import Optional

from app.ingest.embed import DIM, embed
from app.store import Store, utc

SCHEMA_PG = (Path(__file__).resolve().parent.parent / "sql" / "schema_postgres.sql").read_text(encoding="utf-8")
_PK = {"frames": "frame_id", "events": "event_id", "alerts": "alert_id"}
_JSON = re.compile(r"json_extract\(\s*([\w.]+)\s*,\s*'\$\.(\w+)'\s*\)")


def translate(sql: str) -> str:
    """SQLite dialect -> Postgres dialect for the handful of constructs store.py uses."""
    sql = _JSON.sub(r"(\1->>'\2')", sql)
    if sql.lstrip().lower().startswith("insert or replace into rules"):
        sql = re.sub(r"(?i)insert or replace into", "insert into", sql) + (
            " on conflict (rule_id, version) do update set status=excluded.status, spec=excluded.spec, "
            "source_text=excluded.source_text, backtest=excluded.backtest, created_at=excluded.created_at")
    sql = sql.replace("count=count+excluded.count", "count=baseline.count+excluded.count")
    sql = sql.replace("%", "%%").replace("?", "%s")
    m = re.match(r"\s*insert into (\w+)\s*\(", sql, re.I)
    if m and m.group(1) in _PK and "returning" not in sql.lower():
        sql += f" returning {_PK[m.group(1)]}"
    return sql


class _Cursor:
    def __init__(self, cur, returning: bool) -> None:
        self.cur = cur
        self.lastrowid = None
        if returning:
            row = cur.fetchone()
            self.lastrowid = next(iter(row.values())) if row else None

    def fetchall(self):
        return self.cur.fetchall() if self.cur.description else []


class _Conn:
    """sqlite3.Connection look-alike over one psycopg connection."""

    def __init__(self, url: str) -> None:
        import psycopg
        from psycopg.rows import dict_row
        from psycopg.types.string import StrDumperUnknown, TextLoader
        self.pg = psycopg.connect(url, row_factory=dict_row, autocommit=False)
        self.pg.adapters.register_dumper(str, StrDumperUnknown)       # let Postgres type each literal from its column
        for t in ("json", "jsonb"):
            self.pg.adapters.register_loader(t, TextLoader)             # jsonb -> str (shared code json.loads it)

    def execute(self, sql: str, params: tuple = ()):
        q = translate(sql)
        cur = self.pg.cursor()
        try:
            cur.execute(q, params)
        except Exception:
            self.pg.rollback()            # never leave the shared connection in an aborted transaction
            raise
        return _Cursor(cur, " returning " in q.lower())

    def executescript(self, script: str) -> None:
        with self.pg.cursor() as cur:
            cur.execute(script)
        self.pg.commit()

    def commit(self) -> None:
        self.pg.commit()

    def rollback(self) -> None:
        self.pg.rollback()


class PgStore(Store):
    backend = "postgres"

    def __init__(self, url: str) -> None:              # noqa: super().__init__ is SQLite-specific
        self.conn = _Conn(url)
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA_PG.replace("{DIM}", str(DIM)))
            dim = self.conn.execute("select atttypmod from pg_attribute where attrelid='frames'::regclass and attname='embedding'").fetchall()
            if dim and dim[0]["atttypmod"] != DIM:      # embedder switched (offline 256-d <-> Gemini 768-d): rebuild the vector column
                self.conn.executescript(f"drop index if exists frames_emb_idx; alter table frames drop column embedding; "
                                        f"alter table frames add column embedding vector({DIM}); "
                                        f"create index frames_emb_idx on frames using hnsw (embedding vector_cosine_ops);")

    def semantic_search(self, text: str, k: int = 10, start: Optional[str] = None, end: Optional[str] = None) -> list[dict]:
        q = json.dumps(embed(text))
        sql = ("select frame_id,video_id,seq,ts,zone,image_url,description, 1 - (embedding <=> ?) as score from frames "
               "where embedding is not null")
        p: list = [q]
        if start: sql += " and ts>=?"; p.append(utc(start))
        if end: sql += " and ts<=?"; p.append(utc(end))
        sql += " order by embedding <=> ? limit ?"
        p += [q, k * 3]
        rows = [r for r in self._rows(sql, tuple(p)) if r["score"] is not None and r["score"] > 0.05]
        for r in rows:
            r["score"] = round(float(r["score"]), 3)
        return rows[:k]

    def explain(self, sql: str, params: tuple = ()) -> list[str]:
        """Plan lines. Seq scans are disabled for the EXPLAIN only: on a demo-sized table Postgres would rightly prefer a
        seq scan, and the point is to show the query CAN use its index at scale."""
        with self.lock:
            self.conn.execute("set local enable_seqscan = off")
            rows = self.conn.execute("explain " + sql, params).fetchall()
            self.conn.rollback()
        return [r["QUERY PLAN"] for r in rows]

    def clear(self) -> None:
        with self.lock:
            self.conn.execute("truncate alerts, events, frames, videos, baseline, rules, dead_letters, ingest_jobs, tracking_sessions, object_tracks, "
                              "track_observations, authorization_observations, seed_meta restart identity cascade")
            self.conn.commit()
