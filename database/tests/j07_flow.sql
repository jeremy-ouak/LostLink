-- AB#106 / J07. Optional psql test in the disposable lab after migrations 001–006.
-- Use the lab administrator, two fake accounts and no other workers. No Gemini calls.
\set ON_ERROR_STOP on
begin;
set local lock_timeout = '2s';
set local statement_timeout = '15s';

do $$
begin
  if current_database() <> 'lostlink_e1_sandbox' or inet_server_addr() is not null then
    raise exception 'Use a local socket on the disposable LostLink sandbox only';
  end if;
  lock table public.reports, public.match_requests in share row exclusive mode nowait;
  if exists (select from public.reports) or exists (select from public.match_requests) then
    raise exception 'J07 requires an empty sandbox';
  end if;
end;
$$;

-- Create the request via the application RPC. Do not seed a queue row by hand.
create function pg_temp.j07_post(kind text, description text) returns uuid
language plpgsql as $$
declare
  actor uuid := case when kind = 'lost' then 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
                     else 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb' end;
  ack jsonb;
  rid uuid;
begin
  set local role authenticated;
  perform set_config('request.jwt.claims', jsonb_build_object('sub', actor)::text, true);
  ack := public.ll_create_report(kind, 'bags', now(), 'known', description, now(), 'lab');
  reset role;
  rid := (ack->>'report_id')::uuid;
  if not exists (select from public.reports r join public.match_requests q on q.report_id = r.id
                 where r.id = rid and r.owner_id = actor and r.report_type = kind
                   and q.status = 'pending') then
    raise exception 'J07 % did not enqueue a pending request', kind;
  end if;
  return rid;
end;
$$;

-- Only the engine verdict is supplied here. Observe the real SQL state transitions.
create function pg_temp.j07_case(first_kind text, first_text text, second_text text,
                                hit boolean, retry_once boolean) returns void
language plpgsql as $$
declare
  second_kind text := case first_kind when 'lost' then 'found' else 'lost' end;
  a uuid;
  b uuid;
  job jsonb;
  lease1 uuid;
  pairs jsonb;
  result text;
begin
  a := pg_temp.j07_post(first_kind, first_text);
  job := lostlink_private.claim_job();
  if (job->>'id')::uuid is distinct from a or job->'candidates' is distinct from '[]'::jsonb
     or not exists (select from public.match_requests where report_id = a and status = 'processing')
  then raise exception 'J07 first request should have no candidate'; end if;
  result := lostlink_private.finish_job(a, (job->>'v')::bigint, (job->>'lease')::uuid, 'ok', '[]');
  if result is distinct from 'empty' or exists (select from lostlink_private.comparisons)
     or not exists (select from public.match_requests where report_id = a and status = 'completed')
  then raise exception 'J07 first request did not complete empty'; end if;

  b := pg_temp.j07_post(second_kind, second_text);
  job := lostlink_private.claim_job();
  lease1 := (job->>'lease')::uuid;
  if retry_once then
    result := lostlink_private.finish_job(b, (job->>'v')::bigint, lease1, 'retry', '[]');
    if result is distinct from 'retry' or exists (select from lostlink_private.comparisons)
       or not exists (select from public.match_requests where report_id = b and status = 'pending'
                      and attempts = 1 and ready_at > now() and lease is null)
    then raise exception 'J07 temporary failure must defer the same request'; end if;
    if lostlink_private.claim_job() is not null then raise exception 'J07 early retry'; end if;
    -- Advance just this fixture instead of sleeping through the backoff.
    update public.match_requests set ready_at = now() where report_id = b;
    job := lostlink_private.claim_job();
    if (job->>'lease')::uuid is not distinct from lease1
       or lostlink_private.finish_job(b, (job->>'v')::bigint, lease1, 'ok', '[]') is distinct from 'stale'
    then raise exception 'J07 old lease accepted after retry'; end if;
  end if;

  if (job->>'id')::uuid is distinct from b or job->>'kind' is distinct from second_kind
     or job->>'text' is distinct from second_text or (job->>'v')::bigint is distinct from 1
     or job->'candidates' is distinct from jsonb_build_array(
          jsonb_build_object('id', a, 'v', 1, 'text', first_text))
     or not exists (select from public.match_requests where report_id = b and status = 'processing'
                      and attempts = case when retry_once then 2 else 1 end)
  then raise exception 'J07 invalid second claim for % first', first_kind; end if;

  pairs := jsonb_build_array(jsonb_build_object('id', a, 'v', 1, 'hit', hit));
  result := lostlink_private.finish_job(b, 1, (job->>'lease')::uuid, 'ok', pairs);
  if result is distinct from (case when hit then 'suggested' else 'empty' end)
     or lostlink_private.finish_job(b, 1, (job->>'lease')::uuid, 'ok', pairs) is distinct from 'stale'
  then raise exception 'J07 invalid outcome or repeated finish accepted'; end if;

  if (select count(*) from public.reports) <> 2 or (select count(*) from public.match_requests) <> 2
     or (select count(*) from public.match_requests where status = 'completed') <> 2
     or (select count(*) from lostlink_private.comparisons) <> 1
     or not exists (select from lostlink_private.comparisons where suggested = hit
       and loss_id = case first_kind when 'lost' then a else b end and loss_version = 1
       and found_id = case first_kind when 'found' then a else b end and found_version = 1)
     or (select count(*) from lostlink_private.suggestion_events) <> hit::int
     or exists (select from lostlink_private.summary_grants)
  then raise exception 'J07 invalid writes for % first', first_kind; end if;
  raise notice 'J07 % then % | empty then % | retry %', first_kind, second_kind, result, retry_once;
end;
$$;

-- Isolate each pair without deleting any rows.
savepoint empty_lab;
select pg_temp.j07_case('lost', 'תיק עם רוכסן צהוב', 'מצאתי תרמיל עם רוכסן צהוב', true, false);
rollback to empty_lab;
select pg_temp.j07_case('found', 'מזוודה עם ארבעה גלגלים', 'אבדה מזוודה עם ארבעה גלגלים', true, false);
rollback to empty_lab;
select pg_temp.j07_case('lost', 'תיק עם שני כיסים', 'תיק עם שלושה כיסים', false, false);
rollback to empty_lab;
select pg_temp.j07_case('found', 'תרמיל עם כיס רשת', 'איבדתי תיק עם כיס רשת', true, true);
rollback;
do $$ begin raise notice 'J07_SQL_OK | 4 scenarios'; end $$;
