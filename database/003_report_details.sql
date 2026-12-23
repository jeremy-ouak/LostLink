-- F2 / F4. Only the account that filed the report may read it or add a missing clue.
begin;
set local lock_timeout = '5s';
set local search_path = '';
create function lostlink_private.report_details(p_report_id uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
    'report_id', r.id, 'report_type', r.report_type, 'category_code', r.category_code,
    'event_start', r.event_start, 'event_end', r.event_end, 'description', r.description,
    'location_kind', r.location_kind, 'location_label', r.location_label,
    'status', r.status, 'match_status', q.status, 'has_photo', r.photo_id is not null,
    'needs_more_clues', r.report_type='found' and e.report_id is null
  ) from public.reports r
  join public.match_requests q on q.report_id=r.id
  left join lostlink_private.report_evidence e on e.report_id=r.id
  where r.id=p_report_id and r.owner_id=auth.uid()
    and coalesce(auth.jwt()->>'is_anonymous','false')='false';
$$;
create function public.ll_report_details(p_report_id uuid) returns jsonb
language sql stable security invoker set search_path = '' as $$
  select lostlink_private.report_details(p_report_id);
$$;

create function lostlink_private.add_clues(p_report_id uuid, p_private_clues text) returns jsonb
language plpgsql security definer set search_path = '' as $$
begin
  if not exists (select from public.reports r where r.id=p_report_id
      and r.report_type='found' and r.owner_id=auth.uid()
      and coalesce(auth.jwt()->>'is_anonymous','false')='false') then
    return null;
  end if;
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
create function public.ll_add_clues(p_report_id uuid, p_private_clues text) returns jsonb
language sql security invoker set search_path = '' as $$
  select lostlink_private.add_clues(p_report_id,p_private_clues);
$$;
revoke all on function lostlink_private.report_details(uuid), public.ll_report_details(uuid),
  lostlink_private.add_clues(uuid,text), public.ll_add_clues(uuid,text)
  from public, anon, authenticated, service_role;
grant execute on function lostlink_private.report_details(uuid), public.ll_report_details(uuid),
  lostlink_private.add_clues(uuid,text), public.ll_add_clues(uuid,text) to authenticated;
notify pgrst, 'reload schema';
commit;
