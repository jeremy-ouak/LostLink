-- psql ONLY. This file builds fake Auth and two synthetic accounts in a fresh cluster.
-- Never run on a real Supabase database. The pilot script supplies a temporary cluster.
\set ON_ERROR_STOP on
\set QUIET on
\pset format unaligned
\pset tuples_only on
do $$
begin
  if current_database() <> 'lostlink_e1_sandbox' or to_regnamespace('auth') is not null
     or to_regclass('public.item_categories') is not null then
    raise exception 'Use the empty local sandbox only';
  end if;
end;
$$;
create role anon nologin;
create role authenticated nologin;
create role service_role nologin;
create schema auth;
create table auth.users (id uuid primary key);
insert into auth.users values
  ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'),('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb');
create function auth.jwt() returns jsonb language sql stable as $$
 select nullif(current_setting('request.jwt.claims',true),'')::jsonb
$$;
create function auth.uid() returns uuid language sql stable as $$
 select (auth.jwt()->>'sub')::uuid
$$;
grant usage on schema auth to authenticated, anon;
create table public.item_categories (code varchar(40) unique not null, label_he text not null);
create table public.report_types (code text primary key, label_he text, description_he text);
insert into public.item_categories values ('bags','תיקים'),('keys','מפתחות'),('electronics','אלקטרוניקה');
insert into public.report_types values ('lost','איבדתי חפץ','דוגמה'),('found','מצאתי חפץ','דוגמה');
grant select on public.report_types, public.item_categories to anon, authenticated;
create temp table original_categories as table public.item_categories;
create temp table original_types as table public.report_types;
-- Exercise environments where new public tables inherit broad default grants.
alter default privileges in schema public grant all on tables to authenticated, anon, service_role;

\echo BEFORE
\ir ../checks/e1_before.sql
\ir ../001_reports.sql
\echo AFTER
\ir ../checks/e1_after.sql
\echo TESTS
\set lost_in `cat docs/e1/lost.request.json`
\set found_in `cat docs/e1/found.request.json`
\set lost_out `cat docs/e1/lost.response.json`
\set found_out `cat docs/e1/found.response.json`
begin;
create function pg_temp.ok(actual boolean, label text) returns void language plpgsql as $$
begin
  if actual is not true then raise exception 'FAIL %',label; end if;
  raise notice 'PASS %',label;
end;
$$;
create function pg_temp.refuse(statement text, expected text, label text) returns void language plpgsql as $$
begin
  begin
    execute statement;
  exception when others then
    if sqlstate <> expected then
      raise exception 'FAIL % / expected SQLSTATE %, got %: %', label, expected, sqlstate, sqlerrm;
    end if;
    raise notice 'PASS %',label;
    return;
  end;
  raise exception 'FAIL % / accepted unexpectedly', label;
end;
$$;
create function pg_temp.submit(x jsonb) returns jsonb language sql security invoker as $$
 select public.ll_create_report(x->>'report_type', x->>'category_code',
   (x->>'event_start')::timestamptz, x->>'location_kind', x->>'description',
   (x->>'event_end')::timestamptz, x->>'location_label', (x->>'photo_id')::uuid, x->>'private_clues')
$$;
select pg_temp.ok(not exists(table original_categories except table public.item_categories)
 and not exists(table public.item_categories except table original_categories)
 and not exists(table original_types except table public.report_types)
 and not exists(table public.report_types except table original_types),'lookups unchanged');
insert into lostlink_private.report_photos (id,owner_id,object_key) values
 ('11111111-0000-4100-8000-000000000001','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','a/one.jpg'),
 ('22222222-0000-4200-8000-000000000002','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','b/two.jpg');
set local role anon;
select pg_temp.ok((select count(*)=3 from public.item_categories) and
 (select count(*)=2 from public.report_types),'existing home lists still readable');
select pg_temp.refuse('select * from public.reports','42501','anon cannot read');
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown','x')$q$,
 '42501','anon cannot write');
reset role;
set local role authenticated;
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown','x')$q$,
 '42501','missing user identity');
set local request.jwt.claims = '{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","is_anonymous":true}';
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown','x')$q$,
 '42501','anonymous Auth account refused');
set local request.jwt.claims = '{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","is_anonymous":false}';
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown','sample',
 p_owner_id=>'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'::uuid)$q$,
 '42883','no caller-provided owner parameter');
select pg_temp.submit(:'lost_in'::jsonb) as saved_lost \gset
select pg_temp.ok((:'saved_lost'::jsonb - 'report_id') = (:'lost_out'::jsonb - 'report_id')
 and (:'saved_lost'::jsonb->>'report_id')::uuid is not null,'lost example matches response');
select pg_temp.ok((select count(*)=1 from public.reports where owner_id=auth.uid()
  and location_kind='unknown' and event_start<event_end and description is not null),
  'loss saved for session owner with unknown place and time window');
select pg_temp.refuse($q$insert into public.reports default values$q$,'42501','direct insert forbidden');
select pg_temp.refuse($q$update public.reports set status='returned'$q$,'42501','direct update forbidden');
select pg_temp.refuse($q$delete from public.match_requests$q$,'42501','direct deletion forbidden');
select pg_temp.refuse($q$select * from lostlink_private.report_photos$q$,'42501','no storage key read');
select pg_temp.refuse($q$select * from lostlink_private.report_evidence$q$,'42501','no direct evidence read');
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown',E' \t\n ')$q$,
 '23514','blank content');
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown','x',now()-interval '1 day')$q$,
 '23514','reversed dates');
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'known','sample')$q$,
 '23514','known place needs a label');
select pg_temp.refuse($q$select public.ll_create_report('found','keys',now(),'unknown','sample')$q$,
 '23514','found object needs a place');
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown','sample',
 p_location_label=>'stale address')$q$,'23514','unknown place must not retain an address');
select pg_temp.refuse($q$select public.ll_create_report('other','keys',now(),'known','sample',
 p_location_label=>'test')$q$,'23514','unsupported report type');
select pg_temp.refuse($q$select public.ll_create_report('lost','absent',now(),'unknown','x')$q$,
 '23503','unknown category');
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown','x',p_private_clues=>'hint')$q$,
 '22023','no private clue for a loss');
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown',
 p_photo_id=>'22222222-0000-4200-8000-000000000002')$q$,'22023','another owner photo');
select pg_temp.refuse($q$select public.ll_create_report('lost','keys',now(),'unknown','valid text',
 p_photo_id=>'33333333-0000-4300-8000-000000000003')$q$,'22023','unregistered photo even with text');
select pg_temp.ok((select count(*)=1 from public.match_requests),'no request for any rejected save');
select public.ll_create_report('lost','keys',now(),'unknown',
  p_photo_id=>'11111111-0000-4100-8000-000000000001') as photo_only \gset
select pg_temp.ok((select count(*)=1 from public.reports where description is null and photo_id is not null),
 'photo without description');
set local request.jwt.claims = '{"sub":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","is_anonymous":false}';
select pg_temp.ok(not exists (select from public.reports) and not exists(select from public.match_requests),
 'account B cannot read A reports or requests');
select pg_temp.submit(:'found_in'::jsonb) as saved_found \gset
select pg_temp.ok((:'saved_found'::jsonb - 'report_id') = (:'found_out'::jsonb - 'report_id')
 and (:'saved_found'::jsonb->>'report_id')::uuid is not null,'found example matches response without private clues');
select public.ll_create_report('found','keys',now(),'known','key ring',p_location_label=>'Library',
  p_photo_id=>'22222222-0000-4200-8000-000000000002') as both \gset
select pg_temp.ok((:'both'::jsonb->>'needs_more_clues')::boolean and (select count(*)=1 from public.reports
 where description is not null and photo_id is not null),'text + photo, no clues allowed with reminder');
select pg_temp.ok((select count(*)=2 from public.match_requests where status='pending')
 and (select bool_and(owner_id=auth.uid() and event_start=event_end) from public.reports),
 'B sees only own requests, exact time accepted');
set local request.jwt.claims = '{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","is_anonymous":false}';
select pg_temp.ok((select count(*)=2 from public.reports) and
 not exists(select from public.reports where id=(:'saved_found'::jsonb->>'report_id')::uuid),
 'A cannot fetch B report by ID');
reset role;
select pg_temp.ok((select count(*)=1 and bool_and(private_clues=(:'found_in'::jsonb->>'private_clues'))
 from lostlink_private.report_evidence),'evidence stored separately');
select pg_temp.refuse($q$insert into lostlink_private.report_evidence(report_id,private_clues)
 select id,'x' from public.reports where report_type='lost' limit 1$q$,'23503','database enforces found evidence only');
select pg_temp.refuse('insert into public.match_requests(report_id) select id from public.reports limit 1',
 '23505','one request per saved report');
-- Force the last insert to fail. PostgreSQL must roll back both earlier writes.
create function pg_temp.simulate_outage() returns trigger language plpgsql as $$
begin raise exception using errcode='P0001',message='test outage'; end;
$$;
create trigger sandbox_outage before insert on public.match_requests
  for each row execute function pg_temp.simulate_outage();
set local role authenticated;
select pg_temp.refuse($q$select public.ll_create_report('found','keys',now(),'known','x',
 p_location_label=>'test',p_private_clues=>'test clue')$q$,'P0001','simulated request failure');
reset role;
select pg_temp.ok((select count(*)=4 from public.reports)
 and (select count(*)=4 from public.match_requests)
 and (select count(*)=1 from lostlink_private.report_evidence)
 and not exists(select from public.reports r left join public.match_requests m on r.id=m.report_id
                where m.report_id is null),'transaction rolled back with no orphan data');
delete from auth.users where id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
select pg_temp.ok((select count(*)=2 from public.reports)
 and (select count(*)=2 from public.match_requests)
 and not exists(select from lostlink_private.report_evidence)
 and (select count(*)=1 from lostlink_private.report_photos),'account removal only clears its own rows');
rollback;
\echo E1_LOCAL_OK
