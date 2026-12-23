-- LostLink / Sprint 1 / E1. Apply once in the Supabase SQL Editor.
-- Run checks/e1_before.sql first. Existing lookup tables stay untouched.
-- Do not replay this migration against pre-existing objects. A collision aborts it.
begin;
set local lock_timeout = '5s';
set local search_path = '';

do $$
begin
  if not exists (select 1 from public.report_types where code = 'lost')
     or not exists (select 1 from public.report_types where code = 'found')
     or not exists (select 1 from public.item_categories) then
    raise exception 'E1: missing lost/found types or no item category. Check the existing lookup tables.';
  end if;
  if exists (select from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'public' and p.proname = 'll_create_report') then
    raise exception 'E1: ll_create_report already exists. Check the deployed migration.';
  end if;
end;
$$;

-- No existing schema is reused. Keep this schema out of the Data API exposed schemas.
create schema lostlink_private;
revoke all on schema lostlink_private from public, anon, authenticated, service_role;

-- E3 will register a row only after a successful upload into private storage.
-- This is a server-side registry. A browser may not register an arbitrary file.
create table lostlink_private.report_photos (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  object_key text not null unique,
  created_at timestamptz not null default now(),
  unique (owner_id, id),
  constraint photo_relative_key check (
    object_key ~ '[^[:space:]]' and object_key !~ '(^/|:|[?#]|(^|/)\.\.(/|$))'
  )
);

create table public.reports (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  report_type text not null references public.report_types(code),
  category_code text not null references public.item_categories(code),
  description text,
  photo_id uuid,
  event_start timestamptz not null,
  event_end timestamptz not null,
  location_kind text not null,
  location_label text,
  status text not null default 'pending_match',
  created_at timestamptz not null default now(),
  constraint report_kind check (report_type in ('lost','found')),
  constraint report_status check (status in
    ('pending_match','searching','awaiting_return','cancelled','returned')),
  constraint report_has_content check (
    coalesce(description ~ '[^[:space:]]', false) or photo_id is not null
  ),
  constraint report_time_order check (
    isfinite(event_start) and isfinite(event_end) and event_start <= event_end
  ),
  constraint report_location check (
    (location_kind in ('known','approximate') and location_label is not null
     and location_label ~ '[^[:space:]]')
    or (report_type = 'lost' and location_kind = 'unknown' and location_label is null)
  ),
  constraint report_own_photo foreign key (owner_id, photo_id)
    references lostlink_private.report_photos(owner_id, id),
  unique (id, report_type)
);
create index reports_by_owner on public.reports (owner_id, created_at desc);
create index reports_by_category on public.reports (category_code, report_type, status);
create index reports_by_photo on public.reports (owner_id, photo_id) where photo_id is not null;

-- Exactly zero or one private note per found report. None can point to a loss.
create table lostlink_private.report_evidence (
  report_id uuid primary key,
  report_type text generated always as ('found'::text) stored,
  private_clues text not null check (private_clues ~ '[^[:space:]]'),
  created_at timestamptz not null default now(),
  foreign key (report_id, report_type)
    references public.reports(id, report_type) on delete cascade
);

-- The report ID is also the stable key of its one matching request.
create table public.match_requests (
  report_id uuid primary key references public.reports(id) on delete cascade,
  status text not null default 'pending'
    check (status in ('pending','processing','completed','failed')),
  created_at timestamptz not null default now()
);
create index match_requests_queue on public.match_requests (status, created_at);

alter table public.reports enable row level security;
alter table public.match_requests enable row level security;
alter table lostlink_private.report_evidence enable row level security;
alter table lostlink_private.report_photos enable row level security;
revoke all privileges on table public.reports, public.match_requests,
  lostlink_private.report_evidence, lostlink_private.report_photos
  from public, anon, authenticated, service_role;

-- Only the owner reads the report and its matching status. No public feed here.
grant select on public.reports, public.match_requests to authenticated;
create policy reports_owner_read on public.reports for select to authenticated
  using (owner_id = (select auth.uid()));
create policy requests_owner_read on public.match_requests for select to authenticated
  using (exists (
    select 1 from public.reports r
     where r.id = match_requests.report_id and r.owner_id = (select auth.uid())
  ));

-- This private function is the single application write path. Never accept owner_id.
-- Its owner must be the trusted migration role. No dynamic SQL or user-supplied path.
create function lostlink_private.create_report(
  p_report_type text, p_category_code text,
  p_event_start timestamptz, p_location_kind text,
  p_description text, p_event_end timestamptz, p_location_label text,
  p_photo_id uuid, p_private_clues text
) returns jsonb
language plpgsql security definer set search_path = ''
as $$
declare
  v_owner uuid := auth.uid();
  v_id uuid;
  v_clues text := case when p_private_clues ~ '[^[:space:]]' then btrim(p_private_clues) end;
  v_description text := case when p_description ~ '[^[:space:]]' then btrim(p_description) end;
  v_label text := case when p_location_label ~ '[^[:space:]]' then btrim(p_location_label) end;
begin
  if v_owner is null or coalesce(auth.jwt()->>'is_anonymous','false') <> 'false' then
    raise exception using errcode = '42501', message = 'authentication_required';
  end if;
  if p_report_type = 'lost' and v_clues is not null then
    raise exception using errcode = '22023', message = 'clues_only_for_found';
  end if;
  if p_photo_id is not null and not exists (
    select 1 from lostlink_private.report_photos
    where id = p_photo_id and owner_id = v_owner
  ) then
    raise exception using errcode = '22023', message = 'photo_unavailable';
  end if;

  insert into public.reports (
    owner_id, report_type, category_code, description, photo_id,
    event_start, event_end, location_kind, location_label
  ) values (
    v_owner, p_report_type, p_category_code, v_description, p_photo_id,
    p_event_start, coalesce(p_event_end, p_event_start), p_location_kind, v_label
  ) returning id into v_id;

  if v_clues is not null then
    insert into lostlink_private.report_evidence (report_id, private_clues)
      values (v_id, v_clues);
  end if;
  insert into public.match_requests (report_id) values (v_id);

  -- Only this compact acknowledgement is returned to the caller.
  return jsonb_build_object(
    'report_id', v_id, 'report_type', p_report_type,
    'status', 'pending_match', 'match_status', 'pending',
    'needs_more_clues', p_report_type = 'found' and v_clues is null
  );
end;
$$;

-- The exposed entry point runs as the caller. Only this narrow operation is delegated.
create function public.ll_create_report(
  p_report_type text, p_category_code text,
  p_event_start timestamptz, p_location_kind text,
  p_description text default null, p_event_end timestamptz default null,
  p_location_label text default null, p_photo_id uuid default null,
  p_private_clues text default null
) returns jsonb
language sql security invoker set search_path = ''
as $$
  select lostlink_private.create_report(
    p_report_type, p_category_code, p_event_start, p_location_kind,
    p_description, p_event_end, p_location_label, p_photo_id, p_private_clues
  );
$$;

revoke all on function lostlink_private.create_report(text,text,timestamptz,text,text,timestamptz,text,uuid,text)
  from public, anon, authenticated, service_role;
revoke all on function public.ll_create_report(text,text,timestamptz,text,text,timestamptz,text,uuid,text)
  from public, anon, authenticated, service_role;
grant usage on schema lostlink_private to authenticated;
grant execute on function lostlink_private.create_report(text,text,timestamptz,text,text,timestamptz,text,uuid,text)
  to authenticated;
grant execute on function public.ll_create_report(text,text,timestamptz,text,text,timestamptz,text,uuid,text)
  to authenticated;
comment on table public.reports is 'LostLink E1. Private reports, not a public summary.';
comment on table public.match_requests is 'LostLink E1. One pending matching request per new report.';
comment on function public.ll_create_report(text,text,timestamptz,text,text,timestamptz,text,uuid,text)
  is 'LostLink E1. Create report, optional private clues and pending request in one transaction.';
notify pgrst, 'reload schema';
commit;
