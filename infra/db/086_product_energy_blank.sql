-- Energy archive, planning and workbench schema without tariff, source, entity or pilot rows.
create table hc.energy_tariff_snapshot (
  contract_id text not null check(length(btrim(contract_id)) between 1 and 160),
  revision integer not null check(revision > 0),
  base_revision integer not null check(base_revision = revision - 1),
  document jsonb not null,
  document_sha256 text not null check(document_sha256 ~ '^[0-9a-f]{64}$'),
  period_start timestamptz not null,
  period_end timestamptz not null check(period_end > period_start),
  actor text not null check(length(btrim(actor)) between 1 and 160),
  reason text not null check(length(btrim(reason)) between 1 and 500),
  request_id uuid not null,
  created_at timestamptz not null default clock_timestamp(),
  primary key(contract_id,revision),
  unique(contract_id,request_id),
  check ((jsonb_typeof(document) = 'object'
    and document->>'schema' = 'hc.energy.tariff.snapshot.v1'
    and jsonb_typeof(document->'contract_id') = 'string'
    and document->>'contract_id' = contract_id
    and jsonb_typeof(document->'revision') = 'number'
    and document->>'revision' = revision::text
    and document->>'start' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{6})?Z$'
    and document->>'end' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{6})?Z$'
    and (document->>'start')::timestamptz = period_start
    and (document->>'end')::timestamptz = period_end) is true)
);
create index energy_tariff_snapshot_period_idx
  on hc.energy_tariff_snapshot(contract_id,period_start,period_end,revision);
create function hc.energy_tariff_snapshot_immutable() returns trigger language plpgsql as $$
begin raise exception 'energy_tariff_snapshot_immutable' using errcode='55000'; end $$;
create trigger energy_tariff_snapshot_immutable before update or delete or truncate
  on hc.energy_tariff_snapshot for each statement execute function hc.energy_tariff_snapshot_immutable();

create table hc.energy_tariff_p1_day (
  source_id text not null check(length(btrim(source_id)) between 1 and 160),
  bucket_start timestamptz not null,
  artifact_sha256 text not null check(artifact_sha256 ~ '^[0-9a-f]{64}$'),
  document jsonb not null,
  created_at timestamptz not null default clock_timestamp(),
  primary key(source_id,bucket_start,artifact_sha256),
  check ((jsonb_typeof(document)='object'
    and document->>'schema'='hc.energy.tariff.p1.day.v1'
    and document->>'algorithm'='p1-receipt-end-owned-day-v1'
    and document->>'source_id'=source_id
    and document->>'bucket_start' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T00:00:00Z$'
    and (document->>'bucket_start')::timestamptz=bucket_start
    and (document->>'bucket_end')::timestamptz=bucket_start+interval '24 hours'
    and jsonb_typeof(document->'segments')='array'
    and jsonb_array_length(document->'segments')<=512) is true)
);
create function hc.energy_tariff_p1_day_immutable() returns trigger language plpgsql as $$
begin raise exception 'energy_tariff_p1_day_immutable' using errcode='55000'; end $$;
create trigger energy_tariff_p1_day_immutable before update or delete or truncate
  on hc.energy_tariff_p1_day for each statement execute function hc.energy_tariff_p1_day_immutable();

create table hc.energy_tariff_cost_result (
  contract_id text not null,
  result_id uuid not null,
  request_id uuid not null,
  tariff_revision integer not null,
  request_sha256 text not null check(request_sha256 ~ '^[0-9a-f]{64}$'),
  document_sha256 text not null check(document_sha256 ~ '^[0-9a-f]{64}$'),
  document jsonb not null,
  actor text not null check(length(btrim(actor)) between 1 and 160),
  reason text not null check(length(btrim(reason)) between 1 and 500),
  created_at timestamptz not null default clock_timestamp(),
  primary key(contract_id,result_id),
  unique(contract_id,request_id),
  foreign key(contract_id,tariff_revision) references hc.energy_tariff_snapshot(contract_id,revision),
  check ((jsonb_typeof(document)='object'
    and document->>'schema'='hc.energy.cost.archive.v1'
    and document->>'algorithm'='p1-daily-net-cost-archive-v1'
    and document->'preview'->'snapshot_ref'->>'contract_id'=contract_id
    and document->'preview'->'snapshot_ref'->>'revision'=tariff_revision::text
    and document->'preview'->>'mode'='daily_artifacts'
    and document->'preview'->>'can_issue_energy_commands'='false') is true)
);
create index energy_tariff_cost_result_history
  on hc.energy_tariff_cost_result(contract_id,created_at,result_id);
create function hc.energy_tariff_cost_result_immutable() returns trigger language plpgsql as $$
begin raise exception 'energy_tariff_cost_result_immutable' using errcode='55000'; end $$;
create trigger energy_tariff_cost_result_immutable before update or delete or truncate
  on hc.energy_tariff_cost_result for each statement execute function hc.energy_tariff_cost_result_immutable();

create table hc.energy_consumer_constraint_revision (
  entity_id bigint not null references hc.entity(id) on delete restrict,
  revision integer not null check(revision > 0),
  base_revision integer not null check(base_revision = revision - 1),
  document jsonb not null check((jsonb_typeof(document) = 'object'
    and document->>'schema' = 'hc.energy.consumer.constraints.draft.v1') is true),
  document_sha256 text not null check(document_sha256 ~ '^[0-9a-f]{64}$'),
  actor text not null check(length(btrim(actor)) between 1 and 160),
  reason text not null check(length(btrim(reason)) between 1 and 500),
  request_id uuid not null,
  created_at timestamptz not null default clock_timestamp(),
  primary key(entity_id,revision),
  unique(entity_id,request_id)
);
create function hc.energy_constraint_history_immutable() returns trigger language plpgsql as $$
begin raise exception 'energy_constraint_history_immutable' using errcode='55000'; end $$;
create trigger energy_constraint_history_immutable before update or delete or truncate
  on hc.energy_consumer_constraint_revision for each statement execute function hc.energy_constraint_history_immutable();

create table hc.energy_joint_plan (
  plan_id uuid primary key,
  entity_low bigint not null references hc.entity(id),
  entity_high bigint not null references hc.entity(id) check(entity_high>entity_low),
  document jsonb not null check(jsonb_typeof(document)='object' and octet_length(document::text)<=1000000),
  document_sha256 text not null check(document_sha256 ~ '^[0-9a-f]{64}$'),
  request_sha256 text not null check(request_sha256 ~ '^[0-9a-f]{64}$'),
  actor text not null check(length(actor) between 1 and 160),
  created_at timestamptz not null default clock_timestamp()
);
create index energy_joint_plan_pair_created
  on hc.energy_joint_plan(entity_low,entity_high,created_at desc,plan_id desc);
create function hc.energy_joint_plan_immutable() returns trigger language plpgsql as $$
begin raise exception 'energy_joint_plan_immutable' using errcode='55000'; end $$;
create trigger energy_joint_plan_immutable before update or delete or truncate
  on hc.energy_joint_plan for each statement execute function hc.energy_joint_plan_immutable();

create table hc.energy_workbench_event (
  entity_id bigint not null references hc.entity(id),
  revision integer not null check(revision>=1),
  base_revision integer not null check(base_revision=revision-1),
  kind text not null check(kind in ('recommendation','session','outcome')),
  document jsonb not null check(jsonb_typeof(document)='object' and octet_length(document::text)<=250000),
  document_sha256 text not null check(document_sha256 ~ '^[0-9a-f]{64}$'),
  actor text not null check(length(actor) between 1 and 160),
  request_id uuid not null,
  created_at timestamptz not null default clock_timestamp(),
  primary key(entity_id,revision),
  unique(entity_id,request_id)
);
create function hc.energy_workbench_event_immutable() returns trigger language plpgsql as $$
begin raise exception 'energy_workbench_event_immutable' using errcode='55000'; end $$;
create trigger energy_workbench_event_immutable before update or delete or truncate
  on hc.energy_workbench_event for each statement execute function hc.energy_workbench_event_immutable();

create table hc.energy_workbench_pilot (
  entity_id bigint primary key references hc.entity(id),
  document jsonb not null check((jsonb_typeof(document)='object'
    and document->>'schema'='hc.energy.manager.session.v1'
    and document->>'mode'='live'
    and jsonb_typeof(document->'empty_socket_only')='boolean'
    and document->>'empty_socket_only'='true'
    and (document->>'entity_id')::bigint=entity_id
    and document->>'state' in ('planned','start_intent','running','stop_intent','completed',
      'blocked','cancelled','unknown','manual_takeover')) is true)
);

revoke all on hc.energy_tariff_snapshot,hc.energy_tariff_p1_day,hc.energy_tariff_cost_result,
  hc.energy_consumer_constraint_revision,hc.energy_joint_plan,hc.energy_workbench_event,
  hc.energy_workbench_pilot from public,hc_app,hc_lab;
revoke all on function hc.energy_tariff_snapshot_immutable(),hc.energy_tariff_p1_day_immutable(),
  hc.energy_tariff_cost_result_immutable(),hc.energy_constraint_history_immutable(),
  hc.energy_joint_plan_immutable(),hc.energy_workbench_event_immutable() from public,hc_app,hc_lab;
grant select,insert on hc.energy_tariff_snapshot,hc.energy_tariff_p1_day,
  hc.energy_tariff_cost_result,hc.energy_consumer_constraint_revision,
  hc.energy_joint_plan,hc.energy_workbench_event to hc_app;
grant select,insert,update on hc.energy_workbench_pilot to hc_app;
grant select on hc.energy_tariff_snapshot,hc.energy_tariff_p1_day,hc.energy_tariff_cost_result,
  hc.energy_consumer_constraint_revision,hc.energy_joint_plan,hc.energy_workbench_event,
  hc.energy_workbench_pilot to hc_lab;
