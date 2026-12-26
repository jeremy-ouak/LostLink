-- F2/F4, after 003. An explicit decision binds ONE loss to ONE find.
-- Only a trusted database operator/worker can insert or revoke a pair.
-- Creating a report or a pending request never grants access by itself.
begin;
set local lock_timeout = '5s';
set local search_path = '';

create table lostlink_private.summary_grants (
    loss_id uuid not null,
    found_id uuid not null,
    loss_kind text generated always as ('lost'::text) stored,
    found_kind text generated always as ('found'::text) stored,
    created_at timestamptz not null default now(),
    primary key (loss_id, found_id),
    foreign key (loss_id, loss_kind) references public.reports(id, report_type) on delete cascade,
    foreign key (found_id, found_kind) references public.reports(id, report_type) on delete cascade
);
create index summary_grants_by_find on lostlink_private.summary_grants(found_id);
alter table lostlink_private.summary_grants enable row level security;
revoke all on table lostlink_private.summary_grants from public, anon, authenticated, service_role;

-- Look up by the caller's own loss. Do not expose the find's UUID or free text.
-- Recheck current ownership and lifecycle even for previously authorized pairs.
create function lostlink_private.found_summaries(p_loss_id uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
    select jsonb_build_object(
        'loss_id', l.id,
        'summaries', coalesce((
            select jsonb_agg(jsonb_build_object(
                'report_type', f.report_type, 'category_code', f.category_code
            ) order by f.category_code)
            from lostlink_private.summary_grants g
            join public.reports f on f.id = g.found_id
            where g.loss_id = l.id
              and f.report_type = 'found'
              and f.owner_id <> l.owner_id
              and f.status in ('pending_match', 'searching')
        ), '[]'::jsonb)
    )
    from public.reports l
    where l.id = p_loss_id and l.report_type = 'lost'
      and l.status in ('pending_match', 'searching')
      and l.owner_id = auth.uid()
      and coalesce(auth.jwt()->>'is_anonymous', 'false') = 'false';
$$;

create function public.ll_found_summaries(p_loss_id uuid) returns jsonb
language sql stable security invoker set search_path = '' as $$
    select lostlink_private.found_summaries(p_loss_id);
$$;
revoke all on function lostlink_private.found_summaries(uuid), public.ll_found_summaries(uuid)
    from public, anon, authenticated, service_role;
grant execute on function lostlink_private.found_summaries(uuid), public.ll_found_summaries(uuid)
    to authenticated;
notify pgrst, 'reload schema';
commit;
