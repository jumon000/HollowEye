-- HollowEye schema (SQLite flavour; the Postgres+pgvector variant is in sql/schema_postgres.sql)
create table if not exists videos (video_id text primary key, title text, source_url text, summary text, created_at text, summary_source text);
create table if not exists frames (
  frame_id integer primary key autoincrement, video_id text references videos(video_id), seq int not null,
  ts text not null, zone text not null, lat real, lon real, alt_m real, image_url text, description text not null,
  vlm_json text, embedding text, source text not null default 'video');
create index if not exists frames_ts_idx on frames (ts);
create index if not exists frames_video_seq_idx on frames (video_id, seq);
create table if not exists events (
  event_id integer primary key autoincrement, frame_id integer references frames(frame_id) on delete cascade,
  video_id text, ts text not null, track_id text not null, object_type text not null, subtype text, zone text not null,
  action text, attrs text not null default '{}');
create index if not exists events_ts_idx on events (ts);
create index if not exists events_type_ts_idx on events (object_type, ts);
create index if not exists events_track_ts_idx on events (track_id, ts);
create index if not exists events_zone_ts_idx on events (zone, ts);
create index if not exists events_color_idx on events (json_extract(attrs, '$.color'));
create table if not exists rules (
  rule_id text not null, version int not null, status text not null check (status in ('draft','validated','pending_approval','active','disabled')),
  spec text not null, source_text text, backtest text, created_at text, primary key (rule_id, version));
create index if not exists rules_status_idx on rules (status);
create table if not exists alerts (
  alert_id integer primary key autoincrement, ts text not null, video_id text, rule_id text, rule_version int, kind text not null,
  severity text not null, track_id text, frame_id integer references frames(frame_id), zone text, message text not null,
  recommendation text, reasoning text, reasoning_source text, is_info int default 0, acknowledged int default 0);
create index if not exists alerts_ts_idx on alerts (ts);
create index if not exists alerts_sev_idx on alerts (severity, ts);
create table if not exists baseline (zone text, hour int, object_type text, count int not null default 0, primary key (zone, hour, object_type));
create table if not exists ingest_jobs (
  job_id text primary key, video_id text, status text not null check (status in ('queued','running','done','failed')),
  mode text, started_at text, finished_at text, metrics text not null default '{}');
create table if not exists dead_letters (
  id integer primary key autoincrement, job_id text, seq int, jpg_path text, error text, created_at text);
