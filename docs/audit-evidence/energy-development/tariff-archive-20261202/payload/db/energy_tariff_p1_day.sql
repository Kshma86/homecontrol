-- Candidate only. Not registered in production migration runner.
create table hc.energy_tariff_p1_day (
 source_id text not null check(source_id in ('ada-1','esp-p1-1')),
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
begin
 raise exception 'energy_tariff_p1_day_immutable' using errcode='55000';
end $$;
create trigger energy_tariff_p1_day_immutable before update or delete or truncate
 on hc.energy_tariff_p1_day for each statement execute function hc.energy_tariff_p1_day_immutable();
revoke all on hc.energy_tariff_p1_day from public;
revoke all on function hc.energy_tariff_p1_day_immutable() from public;
-- Explicit SELECT/INSERT grants to nonowner materializer required at deployment.
