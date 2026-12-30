-- US08 / AB#107. Apply after 006. Keep 004 and its response unchanged.
-- Both the decision to share and a current positive comparison are needed.
begin;
set local lock_timeout = '5s';
set local search_path = '';

create function lostlink_private.match_reasons(p_loss_id uuid) returns jsonb
language sql stable strict security definer set search_path = '' as $$
  select jsonb_build_object(
    'loss_id', l.id,
    'loss_category', l.category_code,
    'summaries', coalesce((
      select jsonb_agg(jsonb_build_object(
        'report_type', f.report_type, 'category_code', f.category_code
      ))
      from lostlink_private.summary_grants g
      join public.reports f on f.id = g.found_id
      join lostlink_private.comparisons c
        on c.loss_id = l.id and c.loss_version = l.match_version
       and c.found_id = f.id and c.found_version = f.match_version
      where g.loss_id = l.id and c.suggested is true
        and f.report_type = 'found' and f.owner_id <> l.owner_id
        and f.status in ('pending_match', 'searching')
        and f.category_code = l.category_code
    ), '[]'::jsonb)
  )
  from public.reports l
  where l.id = p_loss_id and l.report_type = 'lost'
    and l.status in ('pending_match', 'searching')
    and l.owner_id = auth.uid()
    and coalesce(auth.jwt()->>'is_anonymous', 'false') = 'false';
$$;

create function public.ll_match_reasons(p_loss_id uuid) returns jsonb
language sql stable strict security invoker set search_path = '' as $$
  select lostlink_private.match_reasons(p_loss_id);
$$;
revoke all on function lostlink_private.match_reasons(uuid), public.ll_match_reasons(uuid)
  from public, anon, authenticated, service_role;
grant execute on function lostlink_private.match_reasons(uuid), public.ll_match_reasons(uuid)
  to authenticated;
notify pgrst, 'reload schema';
commit;
