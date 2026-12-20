-- Candidate migration, NOT registered with the production migration runner.
-- Apply once using a migration owner, never the runtime application role.
create table hc.energy_consumer_constraint_revision (
    entity_id bigint not null references hc.entity(id) on delete restrict,
    revision integer not null check (revision > 0),
    base_revision integer not null check (base_revision = revision - 1),
    document jsonb not null check ((jsonb_typeof(document) = 'object'
        and document->>'schema' = 'hc.energy.consumer.constraints.draft.v1') is true),
    document_sha256 text not null check (document_sha256 ~ '^[0-9a-f]{64}$'),
    actor text not null check (length(btrim(actor)) between 1 and 160),
    reason text not null check (length(btrim(reason)) between 1 and 500),
    request_id uuid not null,
    created_at timestamptz not null default clock_timestamp(),
    primary key (entity_id, revision),
    unique (entity_id, request_id)
);

create function hc.energy_constraint_history_immutable() returns trigger
language plpgsql as $$
begin
    raise exception 'energy_constraint_history_immutable' using errcode = '55000';
end;
$$;
create trigger energy_constraint_history_immutable
before update or delete or truncate on hc.energy_consumer_constraint_revision
for each statement execute function hc.energy_constraint_history_immutable();
revoke all on hc.energy_consumer_constraint_revision from public;
-- Deployment must explicitly grant SELECT/INSERT to a dedicated writer role.
-- No approval/state column: a saved draft cannot authorize execution.
