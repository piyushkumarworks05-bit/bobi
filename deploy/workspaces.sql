begin;
create table public.bobi_workspaces (
  owner uuid primary key references auth.users(id) on delete cascade,
  revision uuid not null,
  payload text not null check (octet_length(payload) <= 12000000)
);
alter table public.bobi_workspaces enable row level security;
revoke all on public.bobi_workspaces from public, anon, authenticated;
grant select, insert, update on public.bobi_workspaces to authenticated;
create policy own_workspace on public.bobi_workspaces
  for all to authenticated using ((select auth.uid()) = owner)
  with check ((select auth.uid()) = owner);
commit;
