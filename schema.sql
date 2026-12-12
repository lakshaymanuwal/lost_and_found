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

grant usage on schema public to service_role;
grant all on table public.items to service_role;

-- v2: categories + messages
alter table items add column if not exists category text not null default 'other';
create table if not exists claims (
  id         uuid primary key default gen_random_uuid(),
  item_id    uuid not null references items(id) on delete cascade,
  name       text not null,
  message    text not null,
  contact    text not null,
  created_at timestamptz not null default now()
);
alter table claims enable row level security;
grant all on table public.claims to service_role;
