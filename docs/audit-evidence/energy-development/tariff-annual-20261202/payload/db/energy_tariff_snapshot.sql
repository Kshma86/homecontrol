-- Isolated candidate only: not registered with production migrations.
create table hc.energy_tariff_snapshot (
    contract_id text not null check (length(btrim(contract_id)) between 1 and 160),
    revision integer not null check (revision > 0),
    base_revision integer not null check (base_revision = revision - 1),
    document jsonb not null,
    document_sha256 text not null check (document_sha256 ~ '^[0-9a-f]{64}$'),
    period_start timestamptz not null,
    period_end timestamptz not null check (period_end > period_start),
    actor text not null check (length(btrim(actor)) between 1 and 160),
    reason text not null check (length(btrim(reason)) between 1 and 500),
    request_id uuid not null,
    created_at timestamptz not null default clock_timestamp(),
    primary key (contract_id, revision),
    unique (contract_id, request_id),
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
    on hc.energy_tariff_snapshot (contract_id, period_start, period_end, revision);

create function hc.energy_tariff_snapshot_immutable() returns trigger
language plpgsql as $$
begin
    raise exception 'energy_tariff_snapshot_immutable' using errcode = '55000';
end;
$$;
create trigger energy_tariff_snapshot_immutable
before update or delete or truncate on hc.energy_tariff_snapshot
for each statement execute function hc.energy_tariff_snapshot_immutable();
revoke all on hc.energy_tariff_snapshot from public;
revoke all on function hc.energy_tariff_snapshot_immutable() from public;
-- Deployment must explicitly grant SELECT/INSERT to a nonowner runtime writer.
-- No defaults for contract price/mode, automatic activation, or device authority.
