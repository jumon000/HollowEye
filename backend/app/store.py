"""SQLite store with the same indexes as the Postgres design (see sql/). One shared connection + lock."""
from __future__ import annotations
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.ingest.embed import cosine, embed
from app.models import AlertDraft, EventDraft, Frame

SCHEMA = (Path(__file__).resolve().parent.parent / "sql" / "schema.sql").read_text(encoding="utf-8")


def utc(ts: datetime | str | None) -> Optional[str]:
    if ts is None or ts == "":
        return None
    if isinstance(ts, str):
        ts = datetime.fromisoformat(ts)
    if ts.tzinfo is None:
        from app.config import settings
        ts = ts.replace(tzinfo=settings.tz)
    return ts.astimezone(timezone.utc).isoformat()


class Store:
    backend = "sqlite"

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)

    # ---- writes ---------------------------------------------------------
    def upsert_video(self, video_id: str, title: str = "", source_url: str = "", summary: str = "") -> None:
        with self.lock:
            self.conn.execute("insert into videos(video_id,title,source_url,summary,created_at) values(?,?,?,?,?) "
                              "on conflict(video_id) do update set title=excluded.title, summary=excluded.summary",
                              (video_id, title, source_url, summary, datetime.now(timezone.utc).isoformat()))
            self.conn.commit()

    def set_summary(self, video_id: str, summary: str, source: str = "template") -> None:
        with self.lock:
            self.conn.execute("update videos set summary=?, summary_source=? where video_id=?", (summary, source, video_id))
            self.conn.commit()

    def insert_frame(self, f: Frame) -> int:
        with self.lock:
            cur = self.conn.execute(
                "insert into frames(video_id,seq,ts,zone,lat,lon,alt_m,image_url,description,vlm_json,embedding,source) "
                "values(?,?,?,?,?,?,?,?,?,?,?,?)",
                (f.video_id, f.seq, utc(f.ts), f.zone, f.lat, f.lon, f.alt_m, f.image_url, f.description,
                 json.dumps(f.vlm_json), json.dumps(embed(f.description)), f.source))
            return int(cur.lastrowid)

    def insert_frame_partial(self, f: Frame) -> int:
        """Insert a frame WITHOUT its embedding (a side task fills it in) so the ordered consumer never waits on it."""
        with self.lock:
            cur = self.conn.execute(
                "insert into frames(video_id,seq,ts,zone,lat,lon,alt_m,image_url,description,vlm_json,embedding,source) "
                "values(?,?,?,?,?,?,?,?,?,?,null,?)",
                (f.video_id, f.seq, utc(f.ts), f.zone, f.lat, f.lon, f.alt_m, f.image_url, f.description, json.dumps(f.vlm_json), f.source))
            return int(cur.lastrowid)

    def update_frame_media(self, frame_id: int, image_url: Optional[str] = None, embedding: Optional[list] = None) -> None:
        with self.lock:
            if image_url is not None:
                self.conn.execute("update frames set image_url=? where frame_id=?", (image_url, frame_id))
            if embedding is not None:
                self.conn.execute("update frames set embedding=? where frame_id=?", (json.dumps(embedding), frame_id))

    def upsert_job(self, job_id: str, video_id: str, status: str, mode: str, started: str, finished: Optional[str], metrics: dict) -> None:
        with self.lock:
            self.conn.execute("insert into ingest_jobs(job_id,video_id,status,mode,started_at,finished_at,metrics) values(?,?,?,?,?,?,?) "
                              "on conflict(job_id) do update set status=excluded.status, finished_at=excluded.finished_at, metrics=excluded.metrics",
                              (job_id, video_id, status, mode, started, finished, json.dumps(metrics)))

    def insert_dead_letter(self, job_id: str, seq: int, jpg_path: str, error: str) -> None:
        with self.lock:
            self.conn.execute("insert into dead_letters(job_id,seq,jpg_path,error,created_at) values(?,?,?,?,?)",
                              (job_id, seq, jpg_path, error[:500], datetime.now(timezone.utc).isoformat()))

    def dead_letters(self, job_id: Optional[str] = None) -> list[dict]:
        return self._rows("select * from dead_letters" + (" where job_id=?" if job_id else ""), (job_id,) if job_id else ())

    def ingest_jobs(self) -> list[dict]:
        rows = self._rows("select * from ingest_jobs order by started_at desc")
        for r in rows:
            r["metrics"] = json.loads(r["metrics"] or "{}")
        return rows

    def save_tracks(self, session_id: str, tracks: list[dict], observations: list[tuple]) -> None:
        """Multi-row upsert of track summaries + box observations."""
        with self.lock:
            for i in range(0, len(tracks), 50):
                chunk = tracks[i:i + 50]
                params: list = []
                for t in chunk:
                    params += [t["track_key"], session_id or t["video_id"], t["video_id"], t["track_id"], t["object_type"],
                               utc(t["first_seen"]), utc(t["last_seen"]), json.dumps(t)]
                self.conn.execute("insert into object_tracks(track_key,tracking_session_id,video_id,tracker_id,object_type,first_seen,last_seen,context) values "
                                  + ",".join(["(?,?,?,?,?,?,?,?)"] * len(chunk))
                                  + " on conflict(track_key) do update set last_seen=excluded.last_seen, context=excluded.context", tuple(params))
            for i in range(0, len(observations), 100):
                chunk = observations[i:i + 100]
                self.conn.execute("insert into track_observations(track_key,frame_id,ts,bbox,confidence,zone) values "
                                  + ",".join(["(?,?,?,?,?,?)"] * len(chunk)),
                                  tuple(v for o in chunk for v in (o[0], o[1], utc(o[2]), o[3], o[4], o[5])))
            self.conn.commit()

    def tracks(self, video_id: Optional[str] = None, limit: int = 300) -> list[dict]:
        rows = self._rows("select context from object_tracks" + (" where video_id=?" if video_id else "") + " order by last_seen desc limit ?",
                          ((video_id,) if video_id else ()) + (max(1, min(limit, 1000)),))
        return [json.loads(r["context"]) for r in rows]

    def get_meta(self, key: str) -> Optional[str]:
        r = self._rows("select value from seed_meta where key=?", (key,))
        return r[0]["value"] if r else None

    def set_meta(self, key: str, value: str) -> None:
        with self.lock:
            self.conn.execute("insert into seed_meta(key,value) values(?,?) on conflict(key) do update set value=excluded.value", (key, value))
            self.conn.commit()

    def insert_event(self, e: EventDraft) -> int:
        with self.lock:
            cur = self.conn.execute(
                "insert into events(frame_id,video_id,ts,track_id,object_type,subtype,zone,action,attrs) values(?,?,?,?,?,?,?,?,?)",
                (e.frame_id, e.video_id, utc(e.ts), e.track_id, e.object_type, e.subtype, e.zone, e.action,
                 json.dumps({**e.attrs, **({"bbox": e.bbox} if e.bbox else {})})))
            return int(cur.lastrowid)

    def insert_alert(self, a: AlertDraft, video_id: str = "") -> int:
        with self.lock:
            cur = self.conn.execute(
                "insert into alerts(ts,video_id,rule_id,rule_version,kind,severity,track_id,frame_id,zone,message,recommendation,"
                "reasoning,reasoning_source,is_info) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (utc(a.ts), video_id, a.rule_id, a.rule_version, a.kind, a.severity, a.track_id, a.frame_id, a.zone,
                 a.message, a.recommendation, a.reasoning, a.reasoning_source, int(a.is_info)))
            return int(cur.lastrowid)

    def commit(self) -> None:
        with self.lock:
            self.conn.commit()

    def rollback(self) -> None:
        with self.lock:
            self.conn.rollback()

    def clear(self) -> None:
        with self.lock:
            for t in ("alerts", "events", "frames", "videos", "baseline", "rules", "dead_letters", "ingest_jobs",
                      "tracking_sessions", "object_tracks", "track_observations", "authorization_observations", "seed_meta"):
                self.conn.execute(f"delete from {t}")
            self.conn.commit()

    # ---- reads ----------------------------------------------------------
    def _rows(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def query_events(self, object_type: str | None = None, subtype: str | None = None, zone: str | None = None,
                     start: str | None = None, end: str | None = None, attrs: dict | None = None,
                     track_id: str | None = None, video_id: str | None = None, limit: int = 100,
                     newest_first: bool = False) -> list[dict]:
        """Oldest first by default. newest_first=True returns the LATEST `limit` events (the limit keeps the newest ones)."""
        sql, p = ["select e.*, f.image_url, f.description from events e left join frames f on f.frame_id=e.frame_id where 1=1"], []
        if object_type: sql.append("and e.object_type=?"); p.append(object_type)
        if subtype:
            subs = ("pickup", "truck") if subtype in ("truck", "pickup") else (subtype,)
            sql.append(f"and e.subtype in ({','.join('?' * len(subs))})"); p.extend(subs)
        if zone: sql.append("and e.zone=?"); p.append(zone)
        if start: sql.append("and e.ts>=?"); p.append(utc(start))
        if end: sql.append("and e.ts<=?"); p.append(utc(end))
        if track_id: sql.append("and e.track_id=?"); p.append(track_id)
        if video_id: sql.append("and e.video_id=?"); p.append(video_id)
        for k, v in (attrs or {}).items():
            sql.append(f"and json_extract(e.attrs, '$.{k}')=?" if k.isidentifier() else "and 0"); p.append(v)
        sql.append("order by e.ts desc, e.event_id desc limit ?" if newest_first else "order by e.ts, e.event_id limit ?"); p.append(limit)
        rows = self._rows(" ".join(sql), tuple(p))
        for r in rows: r["attrs"] = json.loads(r["attrs"])
        return rows

    def query_alerts(self, severity: str | None = None, start: str | None = None, end: str | None = None,
                     video_id: str | None = None, limit: int = 200) -> list[dict]:
        sql, p = ["select a.*, f.image_url, f.description as frame_description from alerts a left join frames f on f.frame_id=a.frame_id where 1=1"], []
        if severity: sql.append("and a.severity=?"); p.append(severity)
        if start: sql.append("and a.ts>=?"); p.append(utc(start))
        if end: sql.append("and a.ts<=?"); p.append(utc(end))
        if video_id: sql.append("and a.video_id=?"); p.append(video_id)
        sql.append("order by a.ts, a.alert_id limit ?"); p.append(limit)
        return self._rows(" ".join(sql), tuple(p))

    def query_frames(self, start: str | None = None, end: str | None = None, zone: str | None = None,
                     video_id: str | None = None, limit: int = 100) -> list[dict]:
        sql, p = ["select frame_id,video_id,seq,ts,zone,lat,lon,alt_m,image_url,description,vlm_json,source from frames where 1=1"], []
        if start: sql.append("and ts>=?"); p.append(utc(start))
        if end: sql.append("and ts<=?"); p.append(utc(end))
        if zone: sql.append("and zone=?"); p.append(zone)
        if video_id: sql.append("and video_id=?"); p.append(video_id)
        sql.append("order by ts, frame_id limit ?"); p.append(limit)
        rows = self._rows(" ".join(sql), tuple(p))
        for r in rows: r["vlm_json"] = json.loads(r["vlm_json"] or "{}")
        return rows

    def frames_for_replay(self, video_id: str) -> list[dict]:
        rows = self._rows("select * from frames where video_id=? order by seq", (video_id,))
        for r in rows: r["vlm_json"] = json.loads(r["vlm_json"] or "{}")
        return rows

    def semantic_search(self, text: str, k: int = 10, start: str | None = None, end: str | None = None) -> list[dict]:
        q = embed(text)
        sql, p = "select frame_id,video_id,seq,ts,zone,image_url,description,embedding from frames where 1=1", []
        if start: sql += " and ts>=?"; p.append(utc(start))
        if end: sql += " and ts<=?"; p.append(utc(end))
        scored = []
        for r in self._rows(sql, tuple(p)):
            emb = r.pop("embedding")
            if not emb:                       # frame inserted but its embedding side-task has not finished yet
                continue
            s = cosine(q, json.loads(emb))
            if s > 0.05:
                scored.append({**r, "score": round(s, 3)})
        scored.sort(key=lambda r: -r["score"])
        return scored[:k]

    def object_counts(self, start: str | None = None, end: str | None = None, video_id: str | None = None) -> list[dict]:
        sql = ("select object_type, subtype, json_extract(attrs,'$.color') as color, count(*) as events, "
               "count(distinct track_id) as tracks from events where 1=1")
        p: list[Any] = []
        if start: sql += " and ts>=?"; p.append(utc(start))
        if end: sql += " and ts<=?"; p.append(utc(end))
        if video_id: sql += " and video_id=?"; p.append(video_id)
        return self._rows(sql + " group by 1,2,3 order by events desc", tuple(p))

    def track_history(self, track_id: str) -> list[dict]:
        return self.query_events(track_id=track_id, limit=500)

    def explain(self, sql: str, params: tuple = ()) -> list[str]:
        with self.lock:
            return [r["detail"] for r in self.conn.execute("explain query plan " + sql, params).fetchall()]

    def videos(self) -> list[dict]:
        return self._rows("select v.*, (select count(*) from frames f where f.video_id=v.video_id) as frames, "
                          "(select count(*) from alerts a where a.video_id=v.video_id) as alerts from videos v order by v.video_id")

    # ---- baseline -------------------------------------------------------
    def bump_baseline(self, zone: str, hour: int, object_type: str, n: int = 1) -> None:
        with self.lock:
            self.conn.execute("insert into baseline(zone,hour,object_type,count) values(?,?,?,?) "
                              "on conflict(zone,hour,object_type) do update set count=count+excluded.count", (zone, hour, object_type, n))

    def baseline_counts(self, zone: str, hour: int) -> dict[str, int]:
        return {r["object_type"]: r["count"] for r in self._rows("select object_type,count from baseline where zone=? and hour=?", (zone, hour))}

    # ---- rules ----------------------------------------------------------
    def save_rule(self, rule_id: str, version: int, status: str, spec: dict, source_text: str = "", backtest: dict | None = None) -> None:
        with self.lock:
            self.conn.execute("insert or replace into rules(rule_id,version,status,spec,source_text,backtest,created_at) values(?,?,?,?,?,?,?)",
                              (rule_id, version, status, json.dumps(spec), source_text, json.dumps(backtest) if backtest else None,
                               datetime.now(timezone.utc).isoformat()))
            self.conn.commit()

    def set_rule_status(self, rule_id: str, version: int, status: str) -> None:
        with self.lock:
            self.conn.execute("update rules set status=? where rule_id=? and version=?", (status, rule_id, version))
            self.conn.commit()

    def rules(self) -> list[dict]:
        rows = self._rows("select * from rules order by rule_id, version desc")
        for r in rows:
            r["spec"] = json.loads(r["spec"]); r["backtest"] = json.loads(r["backtest"]) if r["backtest"] else None
        return rows

    def alert_counts_by_rule(self) -> dict[str, int]:
        return {r["rule_id"]: r["n"] for r in self._rows("select rule_id, count(*) n from alerts where rule_id is not null group by rule_id")}


def make_store():
    """Postgres + pgvector when DATABASE_URL is set (production), SQLite otherwise (local demo, tests)."""
    from app.config import settings
    if settings.database_url:
        from app.store_pg import PgStore
        return PgStore(settings.database_url)
    return Store(settings.db_path)
