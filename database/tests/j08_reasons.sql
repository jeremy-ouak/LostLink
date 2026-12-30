-- AB#107. Run with psql as lab administrator on a disposable local database.
-- Requires the two lab owners from e1_local.sql and migrations through 007.
\set ON_ERROR_STOP on
begin;
set local lock_timeout = '2s';
set local statement_timeout = '15s';

do $$
declare
  fn text;
begin
  if current_database() <> 'lostlink_e1_sandbox' or inet_server_addr() is not null then
    raise exception 'Use a local socket on the disposable LostLink sandbox only';
  end if;
  foreach fn in array array['public.ll_match_reasons(uuid)', 'lostlink_private.match_reasons(uuid)']
  loop
    if not has_function_privilege('authenticated', fn, 'execute')
       or has_function_privilege('anon', fn, 'execute')
       or has_function_privilege('service_role', fn, 'execute') then
      raise exception 'J08 unexpected RPC permissions';
    end if;
  end loop;
  if has_table_privilege('authenticated','lostlink_private.summary_grants','SELECT,INSERT,UPDATE,DELETE')
     or has_table_privilege('authenticated','lostlink_private.comparisons','SELECT,INSERT,UPDATE,DELETE')
  then raise exception 'J08 private tables must stay private'; end if;
end;
$$;

-- Expect the exact response, including every allowed field. NULL means invisible.
create function pg_temp.j08_check(scenario text, actor uuid, loss uuid, expected integer,
                                  anonymous boolean default false) returns void
language plpgsql as $$
declare
  actual jsonb;
  wanted jsonb;
begin
  if expected is not null then
    wanted := jsonb_build_object('loss_id',loss,'loss_category','bags','summaries',(
      select coalesce(jsonb_agg(jsonb_build_object('report_type','found','category_code','bags')), '[]')
      from generate_series(1,expected)
    ));
  end if;
  set local role authenticated;
  perform set_config('request.jwt.claims',
    jsonb_build_object('sub',actor,'is_anonymous',anonymous)::text,true);
  actual := public.ll_match_reasons(loss);
  reset role;
  if actual is distinct from wanted then raise exception 'J08 failed: %', scenario; end if;
end;
$$;

do $$
declare
  a uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  b uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
  l uuid := gen_random_uuid();
  other_loss uuid := gen_random_uuid();
  f uuid := gen_random_uuid();
  second_find uuid := gen_random_uuid();
  own_find uuid := gen_random_uuid();
  wrong_category uuid := gen_random_uuid();
  inactive_find uuid := gen_random_uuid();
begin
  insert into public.reports (id, owner_id, report_type, category_code, status, description,
                               event_start, event_end, location_kind, location_label)
  select id, owner_id, kind, category, state, 'Private description', now(), now(), 'known', 'Private place'
  from (values
    (l, a, 'lost', 'bags', 'pending_match'),
    (other_loss, a, 'lost', 'bags', 'searching'),
    (f, b, 'found', 'bags', 'searching'),
    (second_find, b, 'found', 'bags', 'pending_match'),
    (own_find, a, 'found', 'bags', 'searching'),
    (wrong_category, b, 'found', 'keys', 'searching'),
    (inactive_find, b, 'found', 'bags', 'awaiting_return')
  ) t(id, owner_id, kind, category, state);
  insert into lostlink_private.report_evidence(report_id,private_clues) values (f,'Hidden proof');

  perform pg_temp.j08_check('unknown loss',a,gen_random_uuid(),null);
  perform pg_temp.j08_check('own find instead of loss',a,own_find,null);
  perform pg_temp.j08_check('before any comparison',a,l,0);
  insert into lostlink_private.comparisons(loss_id,loss_version,found_id,found_version,suggested)
    values (l,1,f,1,true), (l,1,own_find,1,true), (l,1,wrong_category,1,true),
           (l,1,inactive_find,1,true), (other_loss,1,second_find,1,true);
  perform pg_temp.j08_check('positive without grant',a,l,0);
  insert into lostlink_private.summary_grants(loss_id,found_id)
    values (other_loss,f), (l,second_find), (l,own_find), (l,wrong_category), (l,inactive_find);
  perform pg_temp.j08_check('different pair, same owner, other category or inactive',a,l,0);
  perform pg_temp.j08_check('grant on another loss',a,other_loss,0);
  insert into lostlink_private.comparisons(loss_id,loss_version,found_id,found_version,suggested)
    values (l,1,second_find,1,false);
  perform pg_temp.j08_check('negative with grant',a,l,0);

  insert into lostlink_private.summary_grants(loss_id,found_id) values (l,f);
  perform pg_temp.j08_check('approved, filtered',a,l,1);
  perform pg_temp.j08_check('finder cannot read loss',b,l,null);
  perform pg_temp.j08_check('anonymous owner',a,l,null,true);
  perform pg_temp.j08_check('missing identity',null,l,null);
  delete from lostlink_private.summary_grants where loss_id=l and found_id=f;
  perform pg_temp.j08_check('next read after revocation',a,l,0);

  -- Re-authorize a stale pair deliberately to test each version guard on its own.
  update public.reports set description='Edited find' where id=f;
  insert into lostlink_private.summary_grants(loss_id,found_id) values (l,f);
  perform pg_temp.j08_check('old find version',a,l,0);
  insert into lostlink_private.comparisons(loss_id,loss_version,found_id,found_version,suggested)
    values (l,1,f,2,true);
  perform pg_temp.j08_check('only one current version',a,l,1);
  update public.reports set description='Edited loss' where id=l;
  insert into lostlink_private.summary_grants(loss_id,found_id) values (l,f), (l,second_find);
  perform pg_temp.j08_check('old loss version',a,l,0);
  insert into lostlink_private.comparisons(loss_id,loss_version,found_id,found_version,suggested)
    values (l,2,f,2,true), (l,2,second_find,1,true);
  perform pg_temp.j08_check('two distinct approved pairs',a,l,2);
  update public.reports set status='returned' where id=f;
  perform pg_temp.j08_check('only remaining pair visible',a,l,1);
  update public.reports set status='cancelled' where id=l;
  perform pg_temp.j08_check('inactive loss',a,l,null);
end;
$$;
rollback;
do $$ begin raise notice 'J08_SQL_OK | 18 reads + privilege checks'; end $$;
