-- Manual utility registers. Apply explicitly with the schema owner, never at startup.
begin;
set local lock_timeout = '5s';
set local statement_timeout = '30s';
select pg_advisory_xact_lock(721950065);
create table if not exists hc.utility_meter (
  id bigserial primary key,
  name text not null check (length(name) between 1 and 100),
  kind text not null check (kind in ('electricity', 'gas')),
  register text not null default '' check (length(register) <= 60),
  serial text not null default '' check (length(serial) <= 100),
  billing_month integer not null default 1 check (billing_month between 1 and 12),
  billing_day integer not null default 1 check (billing_day between 1 and 31),
  reminder_enabled boolean not null default true,
  reminder_day integer not null default 1 check (reminder_day between 1 and 31),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create table if not exists hc.utility_reading (
  id bigserial primary key,
  meter_id bigint not null references hc.utility_meter(id),
  read_on date not null,
  value numeric(16,3) not null check (value >= 0),
  note text not null default '' check (length(note) <= 2000),
  is_replacement boolean not null default false,
  previous_final_value numeric(16,3),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (meter_id, read_on),
  check ((is_replacement and previous_final_value >= 0 and previous_final_value is not null)
      or (not is_replacement and previous_final_value is null))
);
-- Seed once, including when the migration is replayed after users rename registers.
create table if not exists hc.utility_schema_version (
  version integer primary key,
  installed_at timestamptz not null default now()
);
with installed as (
  insert into hc.utility_schema_version(version) values (1) on conflict do nothing returning version
)
insert into hc.utility_meter(name, kind, register)
select v.* from (values ('Villanyóra', 'electricity', 'Vételezés'), ('Gázóra', 'gas', '')) v(name,kind,register)
where exists(select 1 from installed);
revoke all on hc.utility_meter, hc.utility_reading, hc.utility_schema_version from public;
revoke all on sequence hc.utility_meter_id_seq, hc.utility_reading_id_seq from public;
grant select, insert, update on hc.utility_meter to hc_app;
grant select, insert, update, delete on hc.utility_reading to hc_app;
grant select on hc.utility_schema_version to hc_app;
grant usage on sequence hc.utility_meter_id_seq, hc.utility_reading_id_seq to hc_app;
grant select on hc.utility_meter, hc.utility_reading, hc.utility_schema_version to hc_lab;
commit;
