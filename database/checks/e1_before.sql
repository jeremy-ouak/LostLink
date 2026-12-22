-- LostLink E1, read only. Expect OK on every line before the first deployment.
-- A missing relation error also means STOP. Nothing in this script creates objects.
with refs(tab) as (
  values ('public.item_categories'::regclass), ('public.report_types'::regclass)
), checks(label, pass) as (
  select (case when tab='public.item_categories'::regclass then '01 · ' else '02 · ' end) || tab::text || '.code — text/varchar, unique', exists(
    select 1 from pg_attribute a join pg_index i on i.indrelid = a.attrelid
    where a.attrelid = tab and a.attname = 'code' and not a.attisdropped
      and a.atttypid in ('text'::regtype,'varchar'::regtype)
      and i.indisunique and i.indisvalid and i.indimmediate and i.indpred is null
      and i.indnkeyatts = 1 and i.indkey[0] = a.attnum
  ) from refs
  union all select '03 · bags, electronics, keys', count(distinct code) = 3
    from public.item_categories where code in ('bags','electronics','keys')
  union all select '04 · lost, found', count(distinct code) = 2
    from public.report_types where code in ('lost','found')
  union all select '05 · Supabase Auth', (
    to_regprocedure('auth.uid()') is not null and to_regprocedure('auth.jwt()') is not null
    and exists (select from pg_attribute where attrelid = to_regclass('auth.users')
                and attname = 'id' and atttypid = 'uuid'::regtype and not attisdropped)
  )
  union all select '06 · Supabase roles', count(*) = 3 from pg_roles
    where rolname in ('anon','authenticated','service_role')
  union all select '07 · public.reports available', to_regclass('public.reports') is null
  union all select '08 · public.match_requests available', to_regclass('public.match_requests') is null
  union all select '09 · lostlink_private available', to_regnamespace('lostlink_private') is null
  union all select '10 · public.ll_create_report available', not exists(
    select from pg_proc p join pg_namespace n on n.oid=p.pronamespace
     where n.nspname='public' and p.proname='ll_create_report')
)
select label as verification, case when pass then 'OK' else 'STOP' end as result
from checks order by label;
