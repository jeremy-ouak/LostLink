-- Test migration on a populated disposable Sprint 1 schema. Executed by lab/init.sh only.
\set ON_ERROR_STOP on
do $$
begin
  if current_database()<>'lostlink_e1_sandbox' or exists(select from public.reports) then
    raise exception 'Fresh lab required';
  end if;
end;
$$;
set role authenticated;
set request.jwt.claims = '{"sub":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","is_anonymous":false}';
select public.ll_create_report('lost','bags',now(),'unknown','migration fixture')->>'report_id' as saved_id \gset
reset role;
reset request.jwt.claims;
create temp table before_jobs as select report_id,status,created_at from public.match_requests;
\ir ../006_report_jobs.sql
do $$
begin
  if (select count(*) from before_jobs)<>1 or
    exists(table before_jobs except select report_id,status,created_at from public.match_requests) or
    (select count(*) from public.match_requests)<>1 then raise exception 'Changed request'; end if;
end;
$$;
delete from public.reports where id=:'saved_id';
\echo JOB_UPGRADE_OK
