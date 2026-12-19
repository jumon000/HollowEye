-- HollowEye on Postgres + pgvector (used when DATABASE_URL is set; SQLite otherwise). Same tables and indexes as schema.sql.
-- Timestamps are ISO-8601 UTC text (identical ordering/semantics to the SQLite build); JSON is jsonb; embeddings are pgvector.
create extension if not exists vector;
create table if not exists videos (video_id text primary key, title text, source_url text, summary text, created_at text, summary_source text);
create table if not exists frames (
  frame_id bigserial primary key, video_id text, seq int not null, ts text not null, zone text not null,
  lat double precision, lon double precision, alt_m double precision, image_url text, description text not null,
  vlm_json jsonb, embedding vector({DIM}), source text not null default 'video');
create index if not exists frames_ts_idx on frames (ts);
create index if not exists frames_video_seq_idx on frames (video_id, seq);
create index if not exists frames_emb_idx on frames using hnsw (embedding vector_cosine_ops);   -- semantic search by meaning
create table if not exists events (
  event_id bigserial primary key, frame_id bigint, video_id text, ts text not null, track_id text not null,
  object_type text not null, subtype text, zone text not null, action text, attrs jsonb not null default '{}');
create index if not exists events_ts_idx on events (ts);
create index if not exists events_type_ts_idx on events (object_type, ts);
create index if not exists events_track_ts_idx on events (track_id, ts);
create index if not exists events_zone_ts_idx on events (zone, ts);
create index if not exists events_color_idx on events ((attrs->>'color'));
create index if not exists events_attrs_gin on events using gin (attrs);                      -- any attribute: make, model, subtype ...
create table if not exists rules (
  rule_id text not null, version int not null, status text not null check (status in ('draft','validated','pending_approval','active','disabled')),
  spec jsonb not null, source_text text, backtest jsonb, created_at text, primary key (rule_id, version));
create index if not exists rules_status_idx on rules (status);
create table if not exists alerts (
  alert_id bigserial primary key, ts text not null, video_id text, rule_id text, rule_version int, kind text not null,
  severity text not null, track_id text, frame_id bigint, zone text, message text not null, recommendation text,
  reasoning text, reasoning_source text, is_info int default 0, acknowledged int default 0);
create index if not exists alerts_ts_idx on alerts (ts);
create index if not exists alerts_sev_idx on alerts (severity, ts);
create table if not exists baseline (zone text, hour int, object_type text, count int not null default 0, primary key (zone, hour, object_type));
create table if not exists ingest_jobs (
  job_id text primary key, video_id text, status text not null check (status in ('queued','running','done','failed')),
  mode text, started_at text, finished_at text, metrics jsonb not null default '{}');
create table if not exists dead_letters (id bigserial primary key, job_id text, seq int, jpg_path text, error text, created_at text);
create table if not exists tracking_sessions (tracking_session_id text primary key, video_id text, camera_id text, tracker_backend text, started_at timestamptz default now(), status text);
create table if not exists object_tracks (track_key text primary key, tracking_session_id text, video_id text, tracker_id text, object_type text, first_seen timestamptz, last_seen timestamptz, context jsonb not null default '{}');
create index if not exists object_tracks_video_idx on object_tracks (video_id, last_seen);
create table if not exists track_observations (observation_id bigserial primary key, track_key text, frame_id bigint, ts timestamptz, bbox text, confidence real, zone text);
create index if not exists track_obs_key_ts_idx on track_observations (track_key, ts);
create index if not exists track_obs_zone_ts_idx on track_observations (zone, ts);
create table if not exists authorization_observations (observation_id bigserial primary key, personnel_id text, video_id text, evidence_type text not null, observed_at timestamptz not null, zone text);
create table if not exists seed_meta (key text primary key, value text);
