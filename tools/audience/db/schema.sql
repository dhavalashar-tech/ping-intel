-- Run this once in Supabase: Dashboard -> SQL Editor -> New query -> paste -> Run.
create table if not exists channel_reports (
  id                  bigint generated always as identity primary key,
  created_at          timestamptz not null default now(),
  channel_id          text not null,
  channel_title       text,
  handle              text,
  subscribers         bigint,
  total_views         bigint,
  video_count         integer,
  videos_analyzed     integer,
  comments_analyzed   integer,
  positive_pct        integer,
  neutral_pct         integer,
  negative_pct        integer,
  avg_engagement_pct  numeric,
  language            text,
  niche               text,
  contact_email       text,    -- only if the creator typed one in
  card                jsonb,   -- the brand-facing fields, grouped (see brand_card() in yt_feedback/storage.py)
  videos              jsonb,   -- per-video title, views, likes, comment count, engagement
  analytics           jsonb,   -- the creator's private YouTube Analytics summary (90 days)
  profile             jsonb,   -- the AI audience profile (themes, brand fit, pitch...)
  model               text,
  input_tokens        integer,
  output_tokens       integer
);
create index if not exists channel_reports_channel_idx on channel_reports (channel_id, created_at desc);

-- Lock the table: only the app's secret key can read or write it. Nobody can use the public key.
alter table channel_reports enable row level security;

-- Creators who opted in to the automatic 30-day refresh. The Google refresh key is stored ENCRYPTED
-- (the decryption key is only in the app's secrets).
create table if not exists creators (
  channel_id          text primary key,
  channel_title       text,
  refresh_token_enc   text not null,
  per_video           integer not null default 50,
  language            text not null default 'English',
  contact_email       text,
  consented_at        timestamptz not null default now(),
  last_refreshed_at   timestamptz not null default now(),
  last_error          text
);
alter table creators enable row level security;

-- Monthly history of Ping's own analysis (no YouTube numbers), kept until the creator deletes their data.
create table if not exists report_trends (
  id                  bigint generated always as identity primary key,
  created_at          timestamptz not null default now(),
  channel_id          text not null,
  positive_pct        integer,
  neutral_pct         integer,
  negative_pct        integer,
  niche               text,
  interests           jsonb,
  sponsor_categories  jsonb,
  brand_safety        text
);
create index if not exists report_trends_channel_idx on report_trends (channel_id, created_at desc);
alter table report_trends enable row level security;

-- Paywall (Razorpay monthly plan). One row per sign-up; Razorpay is the source of truth for status,
-- the app copies it here when the creator signs in. Kept as Ping's own sales record (no YouTube data).
create table if not exists subscriptions (
  id                  bigint generated always as identity primary key,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  sub_id              text not null unique,     -- Razorpay subscription id (sub_...)
  plan_id             text,
  channel_id          text not null,
  channel_title       text,
  amount_inr          integer not null,         -- monthly price at sign-up
  status              text not null default 'created',  -- created | authenticated | active | pending | halted | cancelled | completed | expired
  current_start       timestamptz,              -- the month paid for: start
  current_end         timestamptz,              -- ... and end (next renewal)
  test_mode           boolean not null default true
);
create index if not exists subscriptions_channel_idx on subscriptions (channel_id, created_at desc);
alter table subscriptions enable row level security;

-- What each report really cost to make, to set the price. No YouTube data in it.
create table if not exists report_costs (
  id                  bigint generated always as identity primary key,
  created_at          timestamptz not null default now(),
  kind                text not null,            -- channel | refresh | video
  channel_id          text,
  paid                boolean not null default false,
  model               text,
  input_tokens        integer,
  output_tokens       integer,
  ai_cost_usd         numeric,
  youtube_units       integer,
  analytics_calls     integer,
  comments            integer,
  videos              integer,
  report_ref          text,                     -- links a free preview to the payment that later unlocked it
  preview             boolean not null default false   -- made as a free preview (counts toward the free limit)
);
create index if not exists report_costs_created_idx on report_costs (created_at desc);
alter table report_costs enable row level security;

