-- Hydris PS1 — Organization and Authentication Schema Updates
-- Run this in the Supabase SQL editor to enable multi-tenant organizations.

-- 1. Create Organizations Table
create table if not exists organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  created_at timestamptz default now()
);

-- 2. Create User Profiles Table (extends Supabase auth.users)
create table if not exists user_profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  org_id uuid references organizations(id) on delete cascade,
  role text check (role in ('admin', 'viewer')) default 'viewer',
  created_at timestamptz default now()
);

-- 3. Add org_id to existing sites table
alter table sites add column if not exists org_id uuid references organizations(id);

-- 4. Enable Row Level Security (RLS) on new tables
alter table organizations enable row level security;
alter table user_profiles enable row level security;

-- 5. Define Security Policies

-- Users can only see their own organization
create policy "Users can view their organization" on organizations
  for select using (id in (select org_id from user_profiles where user_profiles.id = auth.uid()));

-- Users can only view their own profile
create policy "Users can view their own profile" on user_profiles
  for select using (id = auth.uid());

-- Sites are isolated by organization
drop policy if exists "public read sites" on sites;
create policy "Users can read sites in their org" on sites
  for select using (org_id in (select org_id from user_profiles where user_profiles.id = auth.uid()));

-- The FastAPI Service-Role bypasses RLS for CRUD operations
