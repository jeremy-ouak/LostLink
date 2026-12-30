-- J06 / AB#105. psql test only, after migrations 001-006 in the disposable lab.
-- Two fake owners. Reserve our own rows so we never consume another queued job.
\set ON_ERROR_STOP on
begin;
set local lock_timeout = '2s';
set local statement_timeout = '15s';

do $test$
declare
  scenario text;
  a uuid;
  b uuid;
  ticket uuid;
  expected text;
  actual text;
  revision bigint;
  pairs jsonb;
  state text;
  positive boolean;
  total integer := 0;
begin
  if current_database() <> 'lostlink_e1_sandbox' or inet_server_addr() is not null then
    raise exception 'Use a local socket on the disposable LostLink sandbox only';
  end if;

  foreach scenario in array array[
    'current', 'empty', 'malformed', 'source_changed', 'old_source_version',
    'candidate_changed', 'source_inactive', 'candidate_inactive', 'expired'
  ] loop
    a := gen_random_uuid();
    b := gen_random_uuid();
    ticket := gen_random_uuid();
    insert into public.reports
      (id, owner_id, report_type, category_code, description, event_start, event_end,
       location_kind, location_label)
    values
      (a, 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'lost', 'bags', 'blue bag',
       now(), now(), 'unknown', null),
      (b, 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'found', 'bags', 'blue backpack',
       now(), now(), 'known', 'test lab');

    if scenario = 'old_source_version' then
      -- Isolate the version check from changes to the lease.
      update public.reports set description = 'new description' where id = a;
    elsif scenario = 'source_inactive' then
      update public.reports set status = 'cancelled' where id = a;
    elsif scenario = 'candidate_inactive' then
      update public.reports set status = 'returned' where id = b;
    end if;

    insert into public.match_requests (report_id, status, attempts, lease, lease_until)
      values (a, 'processing', 1, ticket, clock_timestamp() + interval '90 seconds');
    select match_version into strict revision from public.reports where id = a;
    positive := scenario <> 'empty';
    state := case when scenario = 'malformed' then 'failed' else 'ok' end;
    select jsonb_build_array(jsonb_build_object('id', id, 'v', match_version, 'hit', positive))
      into strict pairs from public.reports where id = b;

    case scenario
      when 'source_changed' then
        update public.reports set description = 'edited bag' where id = a;
        expected := 'stale';
      when 'old_source_version' then
        revision := revision - 1;
        expected := 'stale';
      when 'candidate_changed' then
        update public.reports set description = 'edited backpack' where id = b;
        expected := 'superseded';
      when 'source_inactive' then expected := 'inactive';
      when 'candidate_inactive' then expected := 'superseded';
      when 'expired' then
        update public.match_requests set lease_until = clock_timestamp() - interval '1 second'
          where report_id = a;
        expected := 'stale';
      when 'malformed' then
        pairs := '[]'::jsonb;
        expected := 'failed';
      when 'empty' then expected := 'empty';
      when 'current' then expected := 'suggested';
    end case;

    actual := lostlink_private.finish_job(a, revision, ticket, state, pairs);
    if actual is distinct from expected then
      raise exception 'J06 % expected %, got %', scenario, expected, actual;
    end if;
    if (select count(*) from lostlink_private.comparisons where loss_id = a)
         <> (case when scenario in ('current', 'empty') then 1 else 0 end)
       or (select count(*) from lostlink_private.suggestion_events where loss_id = a)
         <> (case when scenario = 'current' then 1 else 0 end)
       or exists (select from lostlink_private.summary_grants where loss_id = a or found_id = b)
    then
      raise exception 'J06 invalid write in %', scenario;
    end if;
    if scenario in ('current', 'empty') and not exists (
      select from lostlink_private.comparisons
       where loss_id = a and found_id = b and loss_version = 1 and found_version = 1
         and suggested = positive
    ) then
      raise exception 'J06 incorrect comparison in %', scenario;
    end if;
    total := total + 1;
  end loop;
  raise notice 'J06_SQL_OK | % scenarios', total;
end;
$test$;
rollback;
