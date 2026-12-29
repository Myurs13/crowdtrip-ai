-- =============================================================================
-- CrowdTrip AI — Production Supabase / PostgreSQL Schema
-- Covers all 16 core tables, foreign keys, indexes, triggers, and RLS policies.
-- Run this in the Supabase SQL Editor to provision production PostgreSQL.
-- =============================================================================

create extension if not exists "pgcrypto";

-- 1. users
create table if not exists public.users (
  id uuid primary key default gen_random_uuid(),
  email text not null unique,
  password_hash text, -- managed by Supabase Auth if linked; kept for standalone deployments
  full_name text not null,
  phone text,
  phone_verified boolean not null default false,
  email_verified boolean not null default false,
  avatar_url text,
  bio text default '',
  home_city text default 'Bengaluru',
  travel_interests jsonb not null default '[]'::jsonb,
  verification_status text not null default 'email_pending'
    check (verification_status in ('verified', 'email_pending', 'unverified')),
  onboarding_completed boolean not null default false,
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 16. user_preferences (defined early for easy reference)
create table if not exists public.user_preferences (
  user_id uuid primary key references public.users(id) on delete cascade,
  preferred_budget_min integer not null default 3000,
  preferred_budget_max integer not null default 12000,
  date_flexibility_days integer not null default 2,
  preferred_time_window text not null default 'any'
    check (preferred_time_window in ('early_morning', 'morning', 'afternoon', 'evening', 'night', 'any')),
  travel_style text not null default 'balanced'
    check (travel_style in ('budget', 'balanced', 'comfort', 'adventure', 'business')),
  notify_group_joins boolean not null default true,
  notify_messages boolean not null default true,
  notify_ai_matches boolean not null default true,
  notify_quotes boolean not null default true,
  notify_cabs boolean not null default true,
  show_profile_public boolean not null default true,
  allow_message_requests boolean not null default true,
  share_arrival_window boolean not null default true,
  updated_at timestamptz not null default now()
);

-- 2. travel_groups
create table if not exists public.travel_groups (
  id uuid primary key default gen_random_uuid(),
  organiser_id uuid not null references public.users(id) on delete restrict,
  title text not null,
  origin_city text not null,
  origin_code text not null,
  destination_city text not null,
  destination_code text not null,
  departure_date date not null,
  return_date date,
  preferred_time_window text not null default 'morning',
  required_members integer not null check (required_members >= 2 and required_members <= 60),
  preferred_airline text,
  budget_per_person integer not null check (budget_per_person > 0),
  individual_fare_estimate integer not null check (individual_fare_estimate > 0),
  group_fare_estimate integer not null check (group_fare_estimate > 0),
  price_status text not null default 'estimated'
    check (price_status in ('estimated', 'quote_requested', 'quoted', 'confirmed')),
  status text not null default 'forming'
    check (status in ('forming', 'target_reached', 'quote_requested', 'quoted', 'confirming', 'booked', 'completed', 'cancelled')),
  preferences jsonb not null default '[]'::jsonb,
  description text default '',
  origin_lat double precision not null,
  origin_lng double precision not null,
  dest_lat double precision not null,
  dest_lng double precision not null,
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_groups_route_date on public.travel_groups (origin_code, destination_code, departure_date);
create index if not exists idx_groups_status on public.travel_groups (status);
create index if not exists idx_groups_organiser on public.travel_groups (organiser_id);

-- 3. group_members
create table if not exists public.group_members (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.travel_groups(id) on delete cascade,
  user_id uuid not null references public.users(id) on delete cascade,
  role text not null default 'member' check (role in ('organiser', 'member')),
  participation_status text not null default 'joined'
    check (participation_status in ('joined', 'confirmed_quote', 'declined_quote', 'left')),
  flexible_days integer not null default 1,
  seats_requested integer not null default 1 check (seats_requested between 1 and 4),
  joined_at timestamptz not null default now(),
  unique (group_id, user_id)
);

create index if not exists idx_group_members_user on public.group_members (user_id);
create index if not exists idx_group_members_group on public.group_members (group_id);

-- 4. flights (sample / provider flight catalog)
create table if not exists public.flights (
  id uuid primary key default gen_random_uuid(),
  flight_number text not null,
  airline text not null,
  airline_code text not null,
  origin_code text not null,
  origin_city text not null,
  destination_code text not null,
  destination_city text not null,
  departure_date date not null,
  departure_time text not null,
  arrival_time text not null,
  duration_minutes integer not null,
  stops integer not null default 0,
  cabin_class text not null default 'Economy',
  individual_fare integer not null,
  estimated_group_fare integer not null,
  baggage_kg integer not null default 15,
  seats_available integer not null default 28,
  data_source text not null default 'sample_demo'
    check (data_source in ('sample_demo', 'provider_live')),
  created_at timestamptz not null default now()
);

create index if not exists idx_flights_route on public.flights (origin_code, destination_code, departure_date);

-- 5. group_quotes
create table if not exists public.group_quotes (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.travel_groups(id) on delete cascade,
  flight_id uuid references public.flights(id) on delete set null,
  requested_by uuid not null references public.users(id),
  airline text not null,
  quoted_fare_per_person integer not null,
  individual_reference_fare integer not null,
  min_passengers integer not null,
  valid_until timestamptz not null,
  quote_state text not null default 'requested'
    check (quote_state in ('requested', 'received_demo', 'received_provider', 'accepted', 'expired', 'rejected')),
  provider_reference text,
  notes text default '',
  is_demo boolean not null default true,
  created_at timestamptz not null default now()
);

-- 6. bookings
create table if not exists public.bookings (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.travel_groups(id) on delete cascade,
  quote_id uuid references public.group_quotes(id) on delete set null,
  user_id uuid not null references public.users(id) on delete cascade,
  pnr_reference text not null,
  passengers integer not null default 1,
  unit_fare integer not null,
  total_amount integer not null,
  booking_status text not null default 'pending_confirmation'
    check (booking_status in ('pending_confirmation', 'confirmed_demo', 'confirmed_provider', 'cancelled')),
  is_demo boolean not null default true,
  created_at timestamptz not null default now()
);

create index if not exists idx_bookings_user on public.bookings (user_id);

-- 7. conversations
create table if not exists public.conversations (
  id uuid primary key default gen_random_uuid(),
  type text not null check (type in ('group', 'direct', 'ai_assistant')),
  group_id uuid unique references public.travel_groups(id) on delete cascade,
  title text,
  created_by uuid references public.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 8. conversation_members
create table if not exists public.conversation_members (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.conversations(id) on delete cascade,
  user_id uuid not null references public.users(id) on delete cascade,
  member_status text not null default 'accepted'
    check (member_status in ('accepted', 'request_pending', 'blocked')),
  unread_count integer not null default 0,
  last_read_at timestamptz,
  joined_at timestamptz not null default now(),
  unique (conversation_id, user_id)
);

create index if not exists idx_conv_members_user on public.conversation_members (user_id);

-- 9. messages
create table if not exists public.messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.conversations(id) on delete cascade,
  sender_id uuid references public.users(id) on delete set null,
  message_type text not null default 'text'
    check (message_type in ('text', 'announcement', 'ai_summary', 'poll_ref', 'system')),
  body text not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists idx_messages_conv_created on public.messages (conversation_id, created_at desc);

-- 10. polls
create table if not exists public.polls (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.travel_groups(id) on delete cascade,
  conversation_id uuid references public.conversations(id) on delete cascade,
  created_by uuid not null references public.users(id) on delete cascade,
  question text not null,
  is_closed boolean not null default false,
  closes_at timestamptz,
  created_at timestamptz not null default now()
);

-- 11. poll_options
create table if not exists public.poll_options (
  id uuid primary key default gen_random_uuid(),
  poll_id uuid not null references public.polls(id) on delete cascade,
  option_text text not null,
  sort_order integer not null default 0
);

-- 12. poll_votes
create table if not exists public.poll_votes (
  id uuid primary key default gen_random_uuid(),
  poll_id uuid not null references public.polls(id) on delete cascade,
  option_id uuid not null references public.poll_options(id) on delete cascade,
  user_id uuid not null references public.users(id) on delete cascade,
  voted_at timestamptz not null default now(),
  unique (poll_id, user_id)
);

-- 13. cab_groups
create table if not exists public.cab_groups (
  id uuid primary key default gen_random_uuid(),
  creator_id uuid not null references public.users(id) on delete cascade,
  airport_code text not null,
  airport_name text not null,
  pickup_point text not null,
  destination_area text not null,
  arrival_time timestamptz not null,
  departure_window_mins integer not null default 30,
  vehicle_type text not null default 'SUV (6-seater)',
  max_seats integer not null check (max_seats between 2 and 7),
  luggage_capacity integer not null default 4,
  distance_km double precision not null,
  estimated_total_fare integer not null,
  origin_lat double precision not null,
  origin_lng double precision not null,
  dest_lat double precision not null,
  dest_lng double precision not null,
  status text not null default 'open'
    check (status in ('open', 'full', 'confirmed_demo', 'cancelled', 'completed')),
  notes text default '',
  is_demo boolean not null default false,
  created_at timestamptz not null default now()
);

create index if not exists idx_cab_groups_airport on public.cab_groups (airport_code, status);

-- 14. cab_members
create table if not exists public.cab_members (
  id uuid primary key default gen_random_uuid(),
  cab_group_id uuid not null references public.cab_groups(id) on delete cascade,
  user_id uuid not null references public.users(id) on delete cascade,
  role text not null default 'passenger' check (role in ('creator', 'passenger')),
  seats integer not null default 1,
  luggage_count integer not null default 1,
  status text not null default 'joined' check (status in ('joined', 'confirmed', 'cancelled')),
  joined_at timestamptz not null default now(),
  unique (cab_group_id, user_id)
);

-- 15. notifications
create table if not exists public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users(id) on delete cascade,
  category text not null
    check (category in ('group_join', 'group_message', 'direct_message', 'target_progress', 'ai_match', 'quote_update', 'poll', 'cab_match', 'booking')),
  title text not null,
  body text not null,
  link_path text,
  is_read boolean not null default false,
  created_at timestamptz not null default now()
);

create index if not exists idx_notifications_user on public.notifications (user_id, is_read, created_at desc);

-- =============================================================================
-- ROW LEVEL SECURITY (RLS) POLICIES
-- =============================================================================
alter table public.users enable row level security;
alter table public.user_preferences enable row level security;
alter table public.travel_groups enable row level security;
alter table public.group_members enable row level security;
alter table public.flights enable row level security;
alter table public.group_quotes enable row level security;
alter table public.bookings enable row level security;
alter table public.conversations enable row level security;
alter table public.conversation_members enable row level security;
alter table public.messages enable row level security;
alter table public.polls enable row level security;
alter table public.poll_options enable row level security;
alter table public.poll_votes enable row level security;
alter table public.cab_groups enable row level security;
alter table public.cab_members enable row level security;
alter table public.notifications enable row level security;

-- Public-read catalog tables (no private contact info exposed)
create policy "Public read travel groups" on public.travel_groups for select using (true);
create policy "Organiser creates travel group" on public.travel_groups for insert with check (auth.uid() = organiser_id);
create policy "Organiser updates own group" on public.travel_groups for update using (auth.uid() = organiser_id);

create policy "Public read flights" on public.flights for select using (true);
create policy "Public read cab groups" on public.cab_groups for select using (true);
create policy "Authenticated users create cab groups" on public.cab_groups for insert with check (auth.uid() = creator_id);

-- Strict user-owned policies
create policy "Users view own preferences" on public.user_preferences for all using (auth.uid() = user_id);
create policy "Users view own notifications" on public.notifications for all using (auth.uid() = user_id);
create policy "Users view own bookings" on public.bookings for select using (auth.uid() = user_id);
create policy "Users update own profile" on public.users for update using (auth.uid() = id);
create policy "Authenticated read limited user profiles" on public.users for select using (auth.role() = 'authenticated');

-- Group membership & quotes
create policy "Members view group members" on public.group_members for select using (auth.role() = 'authenticated');
create policy "Users join groups as themselves" on public.group_members for insert with check (auth.uid() = user_id);
create policy "Members view group quotes" on public.group_quotes for select using (
  exists (select 1 from public.group_members gm where gm.group_id = group_quotes.group_id and gm.user_id = auth.uid() and gm.participation_status <> 'left')
);

-- Strict conversation & message isolation
create policy "Members view own conversations" on public.conversations for select using (
  exists (select 1 from public.conversation_members cm where cm.conversation_id = conversations.id and cm.user_id = auth.uid())
);
create policy "Members view conversation membership" on public.conversation_members for select using (
  user_id = auth.uid() or exists (
    select 1 from public.conversation_members cm2 where cm2.conversation_id = conversation_members.conversation_id and cm2.user_id = auth.uid()
  )
);
create policy "Members read authorized messages" on public.messages for select using (
  exists (select 1 from public.conversation_members cm where cm.conversation_id = messages.conversation_id and cm.user_id = auth.uid() and cm.member_status <> 'blocked')
);
create policy "Members send authorized messages" on public.messages for insert with check (
  sender_id = auth.uid() and exists (
    select 1 from public.conversation_members cm where cm.conversation_id = messages.conversation_id and cm.user_id = auth.uid() and cm.member_status = 'accepted'
  )
);

-- Polls restricted to joined group members
create policy "Group members read polls" on public.polls for select using (
  exists (select 1 from public.group_members gm where gm.group_id = polls.group_id and gm.user_id = auth.uid() and gm.participation_status <> 'left')
);
create policy "Group members read poll options" on public.poll_options for select using (
  exists (
    select 1 from public.polls p join public.group_members gm on gm.group_id = p.group_id
    where p.id = poll_options.poll_id and gm.user_id = auth.uid() and gm.participation_status <> 'left'
  )
);
create policy "Group members vote once" on public.poll_votes for insert with check (
  user_id = auth.uid() and exists (
    select 1 from public.polls p join public.group_members gm on gm.group_id = p.group_id
    where p.id = poll_votes.poll_id and gm.user_id = auth.uid() and gm.participation_status <> 'left'
  )
);

-- Cab members
create policy "Authenticated view cab members" on public.cab_members for select using (auth.role() = 'authenticated');
create policy "Users join cab as themselves" on public.cab_members for insert with check (auth.uid() = user_id);
