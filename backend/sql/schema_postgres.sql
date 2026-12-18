-- Production variant (Supabase Postgres + pgvector). Same tables; JSONB attrs + GIN, HNSW vector index.
-- NOT wired into the demo (the demo runs on SQLite) - provided for the scale story.
create extension if not exists vector;
create table videos (video_id text primary key, title text, source_url text, summary text, created_at timestamptz default now());
create table frames (
  frame_id bigserial primary key, video_id text references videos(video_id), seq int not null, ts timestamptz not null,
  zone text not null, lat double precision, lon double precision, alt_m real, image_url text, description text not null,
  vlm_json jsonb, embedding vector(768), source text not null default 'video');
create index frames_ts_idx on frames (ts);
create index frames_video_seq_idx on frames (video_id, seq);
create index frames_emb_idx on frames using hnsw (embedding vector_cosine_ops);
create table events (
  event_id bigserial primary key, frame_id bigint references frames(frame_id) on delete cascade, ts timestamptz not null,
  track_id text not null, object_type text not null, subtype text, zone text not null, action text, attrs jsonb not null default '{}');
create index events_ts_idx on events (ts);
create index events_type_ts_idx on events (object_type, ts);
create index events_track_ts_idx on events (track_id, ts);
create index events_zone_ts_idx on events (zone, ts);
create index events_attrs_gin on events using gin (attrs);
create table rules (rule_id text not null, version int not null, status text not null, spec jsonb not null, source_text text,
  backtest jsonb, created_at timestamptz default now(), primary key (rule_id, version));
create table alerts (alert_id bigserial primary key, ts timestamptz not null, rule_id text, rule_version int, kind text not null,
  severity text not null, track_id text, frame_id bigint references frames(frame_id), message text not null, recommendation text,
  reasoning text, acknowledged boolean default false);
create index alerts_ts_idx on alerts (ts);
create table baseline (zone text, hour int, object_type text, count int not null default 0, primary key (zone, hour, object_type));
