"""Group J: Postgres + pgvector backend. Runs when TEST_DATABASE_URL points at a Postgres with the vector extension
(e.g. TEST_DATABASE_URL=postgresql://postgres@localhost/holloweye); skipped otherwise.
The same seed must produce identical frames, events, tracks and alerts on SQLite and Postgres."""
import os

import pytest

from app.seed import seed
from app.store import Store

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture(scope="module")
def pg():
    from app.store_pg import PgStore
    s = PgStore(URL)
    seed(s)
    return s


def _sig(store):
    ev = store.query_events(limit=100000)
    al = store.query_alerts(limit=100000)
    return (len(store.query_frames(limit=100000)), len(ev), sorted({(e["video_id"], e["track_id"]) for e in ev}),
            sorted((a["video_id"], a["ts"], a["rule_id"] or a["kind"], a["message"]) for a in al))


def test_same_results_as_sqlite(pg):
    lite = Store()
    seed(lite)
    assert _sig(pg) == _sig(lite)


def test_attribute_query_uses_index(pg):
    plan = " ".join(pg.explain("select * from events where (attrs->>'color')=?", ("blue",)))
    assert "events_color_idx" in plan


def test_vector_search_by_meaning(pg):
    hits = pg.semantic_search("someone climbing over the wall", 3)
    assert hits and "climb" in hits[0]["description"]
    import json
    from app.ingest.embed import embed
    plan = " ".join(pg.explain("select frame_id from frames order by embedding <=> ? limit 5", (json.dumps(embed("climbing")),)))
    assert "frames_emb_idx" in plan                      # HNSW vector index


def test_attribute_and_time_filters(pg):
    ev = pg.query_events(object_type="vehicle", attrs={"color": "blue"}, start="2026-12-17T00:00:00", end="2026-12-17T23:59:00")
    assert ev and all(e["attrs"]["color"] == "blue" for e in ev)
