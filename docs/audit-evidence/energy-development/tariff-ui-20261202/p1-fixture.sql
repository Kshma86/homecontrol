-- Disposable laboratory schema only. Mirrors the selected production view fields.
create table hc.tariff_p1_fixture (
 sample_id uuid primary key, received_at timestamptz not null,
 source_time timestamptz, source_timestamp text, contract_version integer,
 invalid_fields text[], recording_mode text, continuity_break boolean,
 topic text, adapter_key text not null default 'ada-1',
 provenance_version integer, origin text, source_id text, configuration_version text,
 authentication text, principal_id text, channel_id text, adapter_id text, device_id text,
 measurement_point text, topology text, origin_evidence text, crc_validated boolean,
 crc_evidence text, data_path text, retained boolean, replayed boolean,field_values jsonb
);
create index tariff_p1_fixture_time_idx on hc.tariff_p1_fixture(received_at,sample_id);
create function hc.tariff_p1_readonly_guard() returns boolean language plpgsql volatile as $$
begin
 if current_setting('transaction_read_only') <> 'on' then
  raise exception 'p1_provider_must_use_read_only_snapshot';
 end if;
 return true;
end $$;
create view hc.utility_p1_sample_with_provenance as
 select * from hc.tariff_p1_fixture where hc.tariff_p1_readonly_guard();
grant select on hc.utility_p1_sample_with_provenance to tariff_reader;
