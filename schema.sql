-- Run this once in Supabase: SQL Editor -> New query -> Run
create extension if not exists pgcrypto;

create table if not exists items (
  id          uuid primary key default gen_random_uuid(),
  kind        text not null check (kind in ('lost','found')),
  title       text not null,
  description text,
  location    text,
  event_date  date,
  contact     text not null,
  photo_url   text,
  status      text not null default 'open' check (status in ('open','resolved')),
  secret      uuid not null default gen_random_uuid(),  -- lets the poster close their own post
  created_at  timestamptz not null default now()
);

-- Only the Python server (service role key) can touch the table.
alter table items enable row level security;

-- Public bucket for optional photos
insert into storage.buckets (id, name, public)
values ('item-photos', 'item-photos', true)
on conflict (id) do nothing;
