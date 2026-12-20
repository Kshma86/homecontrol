-- Rebuild the P1 provenance view after the blank recording-policy schema has added
-- recording_mode, policy_revision and continuity_break to the sample table.
-- DROP without CASCADE refuses any unexpected dependent object.
drop view hc.utility_p1_sample_with_provenance;
create view hc.utility_p1_sample_with_provenance with (security_invoker=true) as
  select s.*, p.provenance_version, p.source_id, p.device_id, p.adapter_id,
         p.measurement_point, p.configuration_version, p.topology, p.origin,
         p.origin_evidence, p.crc_validated, p.crc_evidence, p.authentication,
         p.principal_id, p.channel_id, p.data_path, p.retained, p.replayed
  from hc.utility_p1_sample s left join hc.utility_p1_provenance p using(sample_id);
revoke all on hc.utility_p1_sample_with_provenance from public,hc_app,hc_lab;
grant select on hc.utility_p1_sample_with_provenance to hc_app,hc_lab;
