-- Local sandbox only. No permanent grants or test data.
\set ON_ERROR_STOP on
begin;
do $$
begin
  if current_database() <> 'lostlink_e1_sandbox' then raise exception 'Sandbox only'; end if;
  if has_table_privilege('authenticated','lostlink_private.summary_grants','SELECT,INSERT,UPDATE,DELETE')
     or has_table_privilege('anon','lostlink_private.summary_grants','SELECT,INSERT,UPDATE,DELETE')
     or has_function_privilege('anon','public.ll_found_summaries(uuid)','execute')
     or has_function_privilege('anon','lostlink_private.found_summaries(uuid)','execute') then
    raise exception 'Unexpected summary access';
  end if;
end;
$$;
insert into auth.users(id) values ('cccccccc-cccc-4ccc-8ccc-cccccccccccc');

-- The two losses belong to different users. Both have the same category as the finds.
set local role authenticated;
set local request.jwt.claims = '{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","is_anonymous":false}';
select set_config('test.loss',public.ll_create_report('lost','bags',now(),'unknown','Loss A')->>'report_id',true) is not null;
set local request.jwt.claims = '{"sub":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","is_anonymous":false}';
select set_config('test.other',public.ll_create_report('lost','bags',now(),'unknown','Loss C')->>'report_id',true) is not null;
set local request.jwt.claims = '{"sub":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","is_anonymous":false}';
select set_config('test.found',public.ll_create_report('found','bags',now(),'known','Private text',
    null,'Private place',null,'Private clue')->>'report_id',true) is not null;
select set_config('test.second',public.ll_create_report('found','bags',now(),'approximate','Second',
    null,'Campus')->>'report_id',true) is not null;
set local request.jwt.claims = '{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","is_anonymous":false}';
do $$
declare l uuid := current_setting('test.loss')::uuid; f uuid := current_setting('test.found')::uuid;
begin
  if public.ll_found_summaries(l)->'summaries' is distinct from '[]'::jsonb
      or public.ll_found_summaries(f) is not null then raise exception 'Unexpected match'; end if;
  begin
    insert into lostlink_private.summary_grants(loss_id,found_id) values (l,f);
    raise exception 'User may not authorize a pairing';
  exception when insufficient_privilege then null;
  end;
end;
$$;
reset role;
do $$
declare l uuid := current_setting('test.loss')::uuid; f uuid := current_setting('test.found')::uuid;
begin
  begin
    insert into lostlink_private.summary_grants(loss_id,found_id) values (f,l);
    raise exception 'Incorrect report types';
  exception when foreign_key_violation then null;
  end;
  insert into lostlink_private.summary_grants(loss_id,found_id) values (l,f);
  begin
    insert into lostlink_private.summary_grants(loss_id,found_id) values (l,f);
    raise exception 'A duplicate grant was accepted';
  exception when unique_violation then null;
  end;
end;
$$;
set local role authenticated;
do $$
declare l uuid := current_setting('test.loss')::uuid; f uuid := current_setting('test.found')::uuid;
begin
  if public.ll_found_summaries(l) is distinct from jsonb_build_object(
        'loss_id',l,'summaries','[{"report_type":"found","category_code":"bags"}]'::jsonb)
     or public.ll_report_details(f) is not null
     or public.ll_add_clues(f,'no') is not null
     or exists(select from public.reports where id=f)
     or exists(select from public.match_requests where report_id=f)
  then raise exception 'Unexpected access after authorization'; end if;
end;
$$;
set local request.jwt.claims = '{"sub":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","is_anonymous":false}';
do $$
begin
  if public.ll_found_summaries(current_setting('test.loss')::uuid) is not null
     or public.ll_found_summaries(current_setting('test.other')::uuid)->'summaries' is distinct from '[]'::jsonb
  then raise exception 'Third account mismatch'; end if;
end;
$$;
set local request.jwt.claims = '{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","is_anonymous":true}';
do $$
begin
  if public.ll_found_summaries(current_setting('test.loss')::uuid) is not null
     then raise exception 'Anonymous account must not read cards'; end if;
end;
$$;
set local request.jwt.claims = '{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","is_anonymous":false}';
reset role;
do $$
declare l uuid := current_setting('test.loss')::uuid; f uuid := current_setting('test.found')::uuid;
        second_id uuid := current_setting('test.second')::uuid; own_id uuid;
begin
  own_id := (public.ll_create_report('found','bags',now(),'known','Same author',null,'Campus')->>'report_id')::uuid;
  insert into lostlink_private.summary_grants(loss_id,found_id) values (l,own_id);
  update public.reports set status='returned' where id=f;
  if public.ll_found_summaries(l)->'summaries' is distinct from '[]'::jsonb then
     raise exception 'Inactive find or same-account card visible'; end if;
  insert into lostlink_private.summary_grants(loss_id,found_id) values (l,second_id);
  if public.ll_found_summaries(l)->'summaries' is distinct from
        '[{"report_type":"found","category_code":"bags"}]'::jsonb
     then raise exception 'Missing clue should not appear in summary'; end if;
  delete from lostlink_private.summary_grants where found_id=second_id;
  if public.ll_found_summaries(l)->'summaries' is distinct from '[]'::jsonb then
     raise exception 'Revoked permission still active'; end if;
  update public.reports set status='cancelled' where id=l;
  if public.ll_found_summaries(l) is not null then raise exception 'Inactive loss visible'; end if;
  delete from public.reports where id=l;
  if exists(select from lostlink_private.summary_grants where loss_id=l)
     then raise exception 'Orphan grants'; end if;
end;
$$;
rollback;
\echo SUMMARY_SQL_OK
