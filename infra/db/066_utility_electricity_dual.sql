-- Paired import/export readings on one physical electricity meter.
begin;
set local lock_timeout = '5s';
set local statement_timeout = '30s';
select pg_advisory_xact_lock(721950066);
alter table hc.utility_meter add column if not exists dual_register boolean not null default false;
alter table hc.utility_reading add column if not exists export_value numeric(16,3) check (export_value >= 0);
alter table hc.utility_reading add column if not exists previous_final_export_value numeric(16,3)
  check (previous_final_export_value is null or (previous_final_export_value >= 0 and is_replacement and export_value is not null));
with installed as (
  insert into hc.utility_schema_version(version) values (2) on conflict do nothing returning version
)
update hc.utility_meter set dual_register=true,updated_at=now()
where kind='electricity' and name='Villanyóra' and register='Vételezés'
  and exists(select 1 from installed);
-- Existing primary readings retain their values; unknown exports remain NULL.
commit;
