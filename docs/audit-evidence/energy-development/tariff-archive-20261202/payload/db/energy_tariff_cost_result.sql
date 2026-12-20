-- Candidate only. Explicit migration/grants required; no production registration.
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
create index energy_tariff_cost_result_history on hc.energy_tariff_cost_result(contract_id,created_at,result_id);
create function hc.energy_tariff_cost_result_immutable() returns trigger language plpgsql as $$
begin
 raise exception 'energy_tariff_cost_result_immutable' using errcode='55000';
end $$;
create trigger energy_tariff_cost_result_immutable before update or delete or truncate
 on hc.energy_tariff_cost_result for each statement execute function hc.energy_tariff_cost_result_immutable();
revoke all on hc.energy_tariff_cost_result from public;
revoke all on function hc.energy_tariff_cost_result_immutable() from public;
-- Nonowner runtime gets SELECT/INSERT only, collector gets no result write right.
