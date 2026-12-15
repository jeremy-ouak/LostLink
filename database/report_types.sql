begin;

create table public.report_types (
    code text primary key
        check (code in ('lost', 'found')),
    label_he text not null,
    description_he text not null
);

insert into public.report_types
(code, label_he, description_he)
values
(
    'lost',
    'איבדתי חפץ',
    'בחרו את הקטגוריה של החפץ שאיבדתם.'
),
(
    'found',
    'מצאתי חפץ',
    'בחרו את הקטגוריה של החפץ שמצאתם.'
);

alter table public.report_types
enable row level security;

revoke all on table public.report_types
from public, anon, authenticated;

grant select on table public.report_types
to anon, authenticated;

create policy read_report_type_labels
on public.report_types
for select
to anon, authenticated
using (code in ('lost', 'found'));

commit;

select * from public.report_types;