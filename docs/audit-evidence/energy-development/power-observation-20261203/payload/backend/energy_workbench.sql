-- Additive candidate migration; never auto-run on app import.
begin;
set local lock_timeout='3s';set local statement_timeout='10s';
select pg_advisory_xact_lock(764087);
create table hc.energy_workbench_event (
 entity_id bigint not null references hc.entity(id),
 revision integer not null check(revision>=1),
 base_revision integer not null check(base_revision=revision-1),
 kind text not null check(kind in ('recommendation','session','outcome')),
 document jsonb not null check(jsonb_typeof(document)='object' and octet_length(document::text)<=250000),
 document_sha256 text not null check(document_sha256 ~ '^[0-9a-f]{64}$'),
 actor text not null check(length(actor) between 1 and 160),
 request_id uuid not null,created_at timestamptz not null default clock_timestamp(),
 primary key(entity_id,revision),unique(entity_id,request_id)
);
create function hc.energy_workbench_event_immutable() returns trigger language plpgsql as $$
begin raise exception 'energy_workbench_event_immutable' using errcode='55000';end $$;
create trigger energy_workbench_event_immutable before update or delete or truncate
on hc.energy_workbench_event for each statement execute function hc.energy_workbench_event_immutable();
revoke all on hc.energy_workbench_event from public;
revoke all on function hc.energy_workbench_event_immutable() from public;
grant select,insert on hc.energy_workbench_event to hc_app;
create table hc.energy_workbench_pilot (
 entity_id bigint primary key references hc.entity(id),
 document jsonb not null check((jsonb_typeof(document)='object'
   and document->>'schema'='hc.energy.manager.session.v1'
   and document->>'mode'='live'
   and jsonb_typeof(document->'empty_socket_only')='boolean'
   and document->>'empty_socket_only'='true'
   and (document->>'entity_id')::bigint=entity_id
   and document->>'state' in ('planned','start_intent','running','stop_intent','completed','blocked','cancelled','unknown','manual_takeover')) is true)
);
revoke all on hc.energy_workbench_pilot from public;
grant select,insert,update on hc.energy_workbench_pilot to hc_app;
commit;
