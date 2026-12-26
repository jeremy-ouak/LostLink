-- US10. After 005, once, by the trusted migration owner. Never expose the private schema.
begin;
set local search_path = '';
set local lock_timeout = '5s';
create role lostlink_worker nologin;
grant usage on schema lostlink_private to lostlink_worker;

alter table public.reports add column match_version bigint not null default 1;
alter table public.match_requests
  add column ready_at timestamptz not null default now(),
  add column attempts integer not null default 0,
  add column lease uuid,
  add column lease_until timestamptz;
-- No browser, including the owner, needs a worker token.
revoke select on public.match_requests from authenticated;
grant select(report_id, status, created_at) on public.match_requests to authenticated;
create index job_ready on public.match_requests(ready_at,created_at) where status='pending';
create index job_recovery on public.match_requests(lease_until) where status='processing';

create table lostlink_private.comparisons (
  loss_id uuid references public.reports on delete cascade,
  loss_version bigint,
  found_id uuid references public.reports on delete cascade,
  found_version bigint,
  suggested boolean not null,
  created_at timestamptz not null default now(),
  primary key(loss_id,loss_version,found_id,found_version)
);
-- Internal outbox only. No notification, contact or permission is sent or granted.
create table lostlink_private.suggestion_events (
  loss_id uuid, loss_version bigint, found_id uuid, found_version bigint,
  created_at timestamptz not null default now(),
  primary key(loss_id,loss_version,found_id,found_version),
  foreign key(loss_id,loss_version,found_id,found_version)
    references lostlink_private.comparisons on delete cascade
);
create table lostlink_private.job_history (
  report_id uuid references public.reports on delete cascade,
  version bigint not null,
  attempt integer not null,
  outcome text not null check(outcome in
    ('claimed','expired','retry','failed','empty','suggested','superseded','inactive','replay','requeued')),
  recorded_at timestamptz not null default clock_timestamp()
);
create index job_history_by_report on lostlink_private.job_history(report_id,recorded_at);
alter table lostlink_private.comparisons enable row level security;
alter table lostlink_private.suggestion_events enable row level security;
alter table lostlink_private.job_history enable row level security;
revoke all on lostlink_private.comparisons, lostlink_private.suggestion_events,
  lostlink_private.job_history from public, authenticated, anon, service_role, lostlink_worker;

-- Advance the version for changed inputs or entry/exit from the active set.
-- Private evidence is deliberately not a text-comparison input.
create function lostlink_private.version_report() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  new.match_version := old.match_version;
  if (new.report_type,new.owner_id,new.category_code,new.description,new.event_start,new.event_end,
      new.location_kind,new.location_label,new.photo_id,new.status in ('pending_match','searching'))
    is distinct from
     (old.report_type,old.owner_id,old.category_code,old.description,old.event_start,old.event_end,
      old.location_kind,old.location_label,old.photo_id,old.status in ('pending_match','searching')) then
    new.match_version := old.match_version+1;
    delete from lostlink_private.summary_grants where loss_id=old.id or found_id=old.id;
    update public.match_requests set status='pending', ready_at=now(), attempts=0,
      lease=null, lease_until=null where report_id=old.id;
    insert into lostlink_private.job_history values(old.id,new.match_version,0,'requeued');
  end if;
  return new;
end;
$$;
create trigger report_version before update on public.reports
  for each row execute function lostlink_private.version_report();

-- One short transaction. Processing rows inherited from Sprint 1 have no lease.
create function lostlink_private.claim_job() returns jsonb
language plpgsql security definer set search_path='' as $$
declare
  job public.match_requests%rowtype;
  subject public.reports%rowtype;
  batch jsonb;
begin
  select * into job from public.match_requests
    where (status='pending' and ready_at<=now())
       or (status='processing' and (lease_until is null or lease_until<=now()))
    order by ready_at,created_at,report_id limit 1 for update skip locked;
  if not found then return null; end if;
  select * into strict subject from public.reports where id=job.report_id;
  if job.status='processing' then
    insert into lostlink_private.job_history values(subject.id,subject.match_version,job.attempts,'expired');
  end if;
  update public.match_requests set status='processing',attempts=attempts+1,
      lease=gen_random_uuid(),lease_until=clock_timestamp()+interval '90 seconds'
    where report_id=subject.id returning * into job;
  insert into lostlink_private.job_history values(subject.id,subject.match_version,job.attempts,'claimed');
  select coalesce(jsonb_agg(jsonb_build_object('id',r.id,'v',r.match_version,'text',r.description)
      order by r.id),'[]'::jsonb) into batch
    from public.reports r
    where subject.status in ('pending_match','searching') and r.status in ('pending_match','searching')
      and r.owner_id<>subject.owner_id and r.report_type<>subject.report_type
      and subject.description ~ '[^[:space:]]' and r.description ~ '[^[:space:]]'
      and not exists (select from lostlink_private.comparisons c
        where (c.loss_id,c.loss_version,c.found_id,c.found_version) =
          (case when subject.report_type='lost' then subject.id else r.id end,
           case when subject.report_type='lost' then subject.match_version else r.match_version end,
           case when subject.report_type='found' then subject.id else r.id end,
           case when subject.report_type='found' then subject.match_version else r.match_version end));
  return jsonb_build_object('id',subject.id,'v',subject.match_version,'kind',subject.report_type,
     'text',subject.description,'lease',job.lease,'candidates',batch);
end;
$$;

-- Complete one reservation, including all pair results and internal events, atomically.
-- Lock reports in UUID order before the queue row, like the version trigger.
create function lostlink_private.finish_job(p_id uuid,p_version bigint,p_lease uuid,
                                            p_state text,p_pairs jsonb) returns text
language plpgsql security definer set search_path='' as $$
declare
  job public.match_requests%rowtype;
  a public.reports%rowtype;
  b public.reports%rowtype;
  pair record;
  result text;
  saved integer:=0;
  hits integer:=0;
  l uuid; f uuid; lv bigint; fv bigint;
begin
  if p_state is null or p_state not in ('ok','retry','failed')
     or jsonb_typeof(p_pairs) is distinct from 'array' then
    raise exception 'invalid outcome';
  end if;
  perform 1 from public.reports where id=p_id or id in
    (select x.id from jsonb_to_recordset(p_pairs) as x(id uuid)) order by id for update;
  select * into a from public.reports where id=p_id;
  select * into job from public.match_requests where report_id=p_id for update;
  if not found or job.status<>'processing' or job.lease is null or job.lease is distinct from p_lease
    or job.lease_until<=clock_timestamp() or a.match_version is distinct from p_version then
    return 'stale';
  end if;
  if a.status not in ('pending_match','searching') then
    result:='inactive';
  elsif p_state in ('retry','failed') then
    result:=p_state;
  else
    for pair in select * from jsonb_to_recordset(p_pairs) as x(id uuid,v bigint,hit boolean) loop
      select * into b from public.reports where id=pair.id;
      if not found or b.match_version is distinct from pair.v or b.status not in ('pending_match','searching')
          or b.owner_id=a.owner_id or b.report_type=a.report_type or b.description is null
          or a.description is null then continue; end if;
      if a.report_type='lost' then
        l:=a.id; lv:=a.match_version; f:=b.id; fv:=b.match_version;
      else
        l:=b.id; lv:=b.match_version; f:=a.id; fv:=a.match_version;
      end if;
      insert into lostlink_private.comparisons values(l,lv,f,fv,pair.hit) on conflict do nothing;
      if found then
        saved:=saved+1;
        if pair.hit then
          insert into lostlink_private.suggestion_events values(l,lv,f,fv);
          hits:=hits+1;
        end if;
      end if;
    end loop;
    result:=case when hits>0 then 'suggested'
      when saved=0 and jsonb_array_length(p_pairs)>0 then 'superseded'
      when saved=0 and exists(select from lostlink_private.comparisons c
          where (c.loss_id=a.id and c.loss_version=a.match_version)
             or (c.found_id=a.id and c.found_version=a.match_version)) then 'replay'
      else 'empty' end;
  end if;
  insert into lostlink_private.job_history values(a.id,a.match_version,job.attempts,result);
  -- Once the first sweep ends the report remains open for future opposite submissions.
  if p_state='ok' and a.status='pending_match' then
    update public.reports set status='searching' where id=p_id;
  end if;
  update public.match_requests set status=case result when 'retry' then 'pending'
        when 'failed' then 'failed' else 'completed' end, lease=null,lease_until=null,
      ready_at=case when result='retry' then clock_timestamp()
        + make_interval(secs=>least(300,5*(2^least(6,job.attempts-1))::int)) else ready_at end
    where report_id=a.id;
  return result;
end;
$$;
revoke all on function lostlink_private.version_report(),lostlink_private.claim_job(),
  lostlink_private.finish_job(uuid,bigint,uuid,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function lostlink_private.claim_job(),
  lostlink_private.finish_job(uuid,bigint,uuid,text,jsonb) to lostlink_worker;
notify pgrst,'reload schema';
commit;
