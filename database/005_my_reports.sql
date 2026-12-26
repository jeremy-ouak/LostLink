-- US06 after 004, apply once. Preserve owner RLS, including on the request status.
begin;
set local lock_timeout='5s';
set local search_path='';
create function public.ll_my_reports() returns jsonb
language sql stable security invoker set search_path='' as $$
  select jsonb_build_object('reports', coalesce(jsonb_agg(jsonb_build_object(
    'report_id', r.id, 'report_type', r.report_type, 'category_code', r.category_code,
    'event_start', r.event_start, 'status', r.status, 'match_status', q.status
  ) order by r.created_at desc, r.id), '[]'::jsonb))
  from public.reports r join public.match_requests q on q.report_id=r.id
  where r.owner_id=auth.uid() and coalesce(auth.jwt()->>'is_anonymous','false')='false';
$$;
revoke all on function public.ll_my_reports() from public, anon, authenticated, service_role;
grant execute on function public.ll_my_reports() to authenticated;

-- Recheck availability under lock in the write path, even for a stale client.
create or replace function lostlink_private.add_clues(p_report_id uuid, p_private_clues text)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
  perform 1 from public.reports r where r.id=p_report_id and r.report_type='found'
    and r.status in ('pending_match','searching') and r.owner_id=auth.uid()
    and coalesce(auth.jwt()->>'is_anonymous','false')='false' for update;
  if not found then return null; end if;
  if p_private_clues is null or length(p_private_clues)>1000 or p_private_clues !~ '[^[:space:]]' then
    raise exception using errcode='22023', message='invalid_clues';
  end if;
  insert into lostlink_private.report_evidence(report_id,private_clues)
    values(p_report_id,btrim(p_private_clues)) on conflict (report_id) do nothing;
  if not found then
    raise exception using errcode='23505', message='already_completed';
  end if;
  return jsonb_build_object('report_id',p_report_id,'needs_more_clues',false);
end;
$$;
notify pgrst, 'reload schema';
commit;
