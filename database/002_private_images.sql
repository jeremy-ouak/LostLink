-- E3 after E1. Pilot only. No new service key, bucket or public download URL.
begin;
set local lock_timeout = '5s';
set local search_path = '';
create table lostlink_private.photo_bytes (
  photo_id uuid primary key references lostlink_private.report_photos(id) on delete cascade,
  jpeg bytea not null check (octet_length(jpeg) between 4 and 786432
    and substring(jpeg from 1 for 3) = decode('ffd8ff','hex')
    and substring(jpeg from octet_length(jpeg)-1 for 2) = decode('ffd9','hex'))
);
alter table lostlink_private.photo_bytes enable row level security;
revoke all on lostlink_private.photo_bytes from public, anon, authenticated, service_role;

-- Same transaction as E1. The browser cannot select a path, another photo or its owner.
create function lostlink_private.create_with_photo(
  p_report_type text, p_category_code text, p_event_start timestamptz, p_location_kind text,
  p_description text, p_event_end timestamptz, p_location_label text,
  p_private_clues text, p_photo_base64 text
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  owner uuid := auth.uid();
  photo uuid := gen_random_uuid();
begin
  if owner is null or coalesce(auth.jwt()->>'is_anonymous','false') <> 'false' then
    raise exception using errcode = '42501', message = 'authentication_required';
  end if;
  if p_photo_base64 is null or octet_length(p_photo_base64) not between 8 and 1048576 then
    raise exception using errcode = '22023', message = 'invalid_photo';
  end if;
  insert into lostlink_private.report_photos(id,owner_id,object_key)
    values(photo, owner, 'db/' || photo::text || '.jpg');
  insert into lostlink_private.photo_bytes(photo_id,jpeg) values(photo,decode(p_photo_base64,'base64'));
  return lostlink_private.create_report(p_report_type,p_category_code,p_event_start,
    p_location_kind,p_description,p_event_end,p_location_label,photo,p_private_clues);
end;
$$;
create function public.ll_create_with_photo(
  p_report_type text, p_category_code text, p_event_start timestamptz, p_location_kind text,
  p_description text, p_event_end timestamptz, p_location_label text,
  p_private_clues text, p_photo_base64 text
) returns jsonb language sql security invoker set search_path = '' as $$
  select lostlink_private.create_with_photo(p_report_type,p_category_code,p_event_start,
    p_location_kind,p_description,p_event_end,p_location_label,p_private_clues,p_photo_base64);
$$;
revoke all on function lostlink_private.create_with_photo(text,text,timestamptz,text,text,timestamptz,text,text,text),
 public.ll_create_with_photo(text,text,timestamptz,text,text,timestamptz,text,text,text)
 from public, anon, authenticated, service_role;
grant execute on function lostlink_private.create_with_photo(text,text,timestamptz,text,text,timestamptz,text,text,text),
 public.ll_create_with_photo(text,text,timestamptz,text,text,timestamptz,text,text,text)
 to authenticated;
notify pgrst, 'reload schema';
commit;
