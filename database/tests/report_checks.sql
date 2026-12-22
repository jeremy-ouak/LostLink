-- Test database only. Never run against Supabase.
\set ON_ERROR_STOP on
do $$
begin
 if current_database() <> 'lostlink_e1_sandbox' then raise exception 'Sandbox only'; end if;
end;
$$;
begin;
do $$
begin
  if has_table_privilege('authenticated','lostlink_private.photo_bytes','SELECT')
     or has_table_privilege('anon','lostlink_private.photo_bytes','SELECT')
     or has_function_privilege('anon','public.ll_report_details(uuid)','execute')
     or has_function_privilege('anon','public.ll_add_clues(uuid,text)','execute')
     or has_function_privilege('anon','public.ll_create_with_photo(text,text,timestamptz,text,text,timestamptz,text,text,text)','execute')
  then raise exception 'unexpected privileges'; end if;
end;
$$;
set local role authenticated;
set local request.jwt.claims = '{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","is_anonymous":false}';
do $$
declare x jsonb; r uuid; j text := encode(decode('ffd8ff00ffd9','hex'),'base64');
begin
  begin
    perform public.ll_create_with_photo('lost','missing',now(),'unknown',null,null,null,null,j);
    raise exception 'bad category accepted';
  exception when foreign_key_violation then null; end;
  begin
    perform public.ll_create_with_photo('lost','bags',now(),'unknown',null,null,null,null,'YWJjZGU=');
    raise exception 'invalid image accepted';
  exception when check_violation then null; end;
  x := public.ll_create_with_photo('found','keys',now(),'known',null,null,'lab',null,j);
  r := (x->>'report_id')::uuid;
  if x->>'needs_more_clues' is distinct from 'true' then raise exception 'missing reminder'; end if;
  perform set_config('lab.id',r::text,true);
  perform set_config('request.jwt.claims','{"sub":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"}',true);
  if public.ll_report_details(r) is not null or public.ll_add_clues(r,'guess') is not null
    or exists(select from public.match_requests where report_id=r) then raise exception 'foreign data'; end if;
  perform set_config('request.jwt.claims','{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}',true);
  perform public.ll_add_clues(r,'hidden');
  begin
    perform public.ll_add_clues(r,'overwritten');
    raise exception 'double clue';
  exception when unique_violation then null; end;
  x := public.ll_report_details(r);
  if x->>'needs_more_clues' is distinct from 'false' or x->>'has_photo' is distinct from 'true'
   or x->>'match_status' is distinct from 'pending' or x::text like '%hidden%'
   or x ?| array['private_clues','photo_id','owner_id','object_key','jpeg'] then
   raise exception 'incorrect redaction'; end if;
end;
$$;
reset role;
do $$
begin
 if (select count(*) from public.reports)<>1 or (select count(*) from public.match_requests)<>1
 or (select count(*) from lostlink_private.report_photos)<>1 or (select count(*) from lostlink_private.photo_bytes)<>1
 or (select count(*) from lostlink_private.report_evidence where private_clues='hidden')<>1 then
   raise exception 'unexpected count after failed transaction'; end if;
 delete from auth.users where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
 if exists(select from lostlink_private.photo_bytes) or exists(select from public.reports)
 or exists(select from public.match_requests) then raise exception 'orphan rows'; end if;
end;
$$;
rollback;
\echo REPORTS_SQL_OK
