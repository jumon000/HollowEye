-- Multi-object tracking, behaviour and authorisation context (Postgres). schema_postgres.sql includes the same tables.
create table if not exists tracking_sessions (tracking_session_id text primary key, video_id text, camera_id text, tracker_backend text, started_at timestamptz default now(), status text);
create table if not exists object_tracks (track_key text primary key, tracking_session_id text, video_id text, tracker_id text, object_type text, first_seen timestamptz, last_seen timestamptz, context jsonb not null default '{}');
create index if not exists object_tracks_video_idx on object_tracks (video_id, last_seen);
create table if not exists track_observations (observation_id bigserial primary key, track_key text, frame_id bigint, ts timestamptz, bbox text, confidence real, zone text);
create index if not exists track_obs_key_ts_idx on track_observations (track_key, ts);
create index if not exists track_obs_zone_ts_idx on track_observations (zone, ts);
create table if not exists authorization_observations (observation_id bigserial primary key, personnel_id text, video_id text, evidence_type text not null, observed_at timestamptz not null, zone text);
create table if not exists seed_meta (key text primary key, value text);
