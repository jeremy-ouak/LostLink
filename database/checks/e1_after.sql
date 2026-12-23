-- LostLink E1. Read-only checks for the migration owner. No test accounts required.
with targets(obj) as (
  values ('public.reports'::regclass), ('public.match_requests'::regclass),
         ('lostlink_private.report_photos'::regclass), ('lostlink_private.report_evidence'::regclass)
), checks(label,pass) as (
  select '01 · RLS on all four tables',
    count(*) = 4 and bool_and(c.relrowsecurity) from targets join pg_class c on obj=c.oid
  union all select '02 · anon has no direct data access',
    bool_and(not has_table_privilege('anon',obj,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE')) from targets
  union all select '03 · authenticated cannot write directly',
    bool_and(not has_table_privilege('authenticated',obj,'INSERT,UPDATE,DELETE,TRUNCATE')) from targets
  union all select '04 · private metadata and clues are restricted',
    not has_table_privilege('authenticated','lostlink_private.report_photos','SELECT') and
    not has_table_privilege('authenticated','lostlink_private.report_evidence','SELECT')
  union all select '05 · authenticated can read subject to RLS',
    has_table_privilege('authenticated','public.reports','SELECT') and
    has_table_privilege('authenticated','public.match_requests','SELECT') and
    (select count(*)=2 from pg_policies where schemaname='public' and
      (tablename,policyname) in (('reports','reports_owner_read'),('match_requests','requests_owner_read')))
  union all select '06 · authenticated RPC only, no anon access',
    count(*)=1 and bool_and(has_function_privilege('authenticated',p.oid,'EXECUTE')
      and not has_function_privilege('anon',p.oid,'EXECUTE') and not p.prosecdef)
    from pg_proc p join pg_namespace n on p.pronamespace=n.oid
    where p.proname='ll_create_report' and n.nspname='public'
  union all select '07 · all reports have a matching request',
    not exists(select from public.reports r left join public.match_requests m on m.report_id=r.id
               where m.report_id is null)
  union all select '08 · existing categories retained', count(distinct code)=3
    from public.item_categories where code in ('bags','electronics','keys')
  union all select '09 · existing types retained', count(distinct code)=2
    from public.report_types where code in ('lost','found')
)
select label as verification, case when pass then 'OK' else 'STOP' end as result
from checks order by label;
