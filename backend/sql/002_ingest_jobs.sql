-- Postgres migration for the streaming ingest (the SQLite equivalent lives in schema.sql)
alter table frames alter column image_url drop not null;      -- filled later by a side task when media goes to object storage
create table if not exists ingest_jobs (
  job_id       text primary key,
  video_id     text references videos(video_id),
  status       text not null check (status in ('queued','running','done','failed')),
  mode         text,
  started_at   timestamptz default now(),
  finished_at  timestamptz,
  metrics      jsonb not null default '{}'   -- sampled, kept, described, dead_lettered, ttfa_ms, p50/p95 vlm_ms
);
create table if not exists dead_letters (
  id          bigserial primary key,
  job_id      text references ingest_jobs(job_id),
  seq         int,
  jpg_path    text,
  error       text,
  created_at  timestamptz default now()
);
