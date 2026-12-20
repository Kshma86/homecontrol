-- Final 069–070 P1 configuration schema. No adapter or source is selected here.
create table hc.utility_p1_recording_policy (
  adapter_key text primary key check (length(adapter_key) between 1 and 40),
  thinning_enabled boolean not null default false,
  policy_version smallint not null default 1 check (policy_version=1),
  revision bigint not null default 1 check (revision>0),
  updated_at timestamptz not null default now()
);
alter table hc.utility_p1_sample
  add column recording_mode text not null default 'full'
    check(recording_mode in ('full','thinned','checkpoint')),
  add column policy_revision bigint,
  add column continuity_break boolean not null default false;
comment on column hc.utility_p1_sample.field_values is
  'full/checkpoint: all contract fields; thinned: stored fields plus clock/identity context. Absent key is not a missing measurement.';
create table hc.utility_p1_source (
  singleton boolean primary key default true check(singleton),
  source_id text not null check(length(source_id) between 1 and 160),
  revision bigint not null default 1 check(revision>0),
  updated_at timestamptz not null default now()
);
comment on table hc.utility_p1_source is
  'Selected P1 transport, set explicitly during installation. No source is selected by this migration.';
revoke all on hc.utility_p1_recording_policy,hc.utility_p1_source from public,hc_app,hc_lab;
grant select on hc.utility_p1_recording_policy,hc.utility_p1_source to hc_app,hc_lab;
grant update(thinning_enabled,revision,updated_at) on hc.utility_p1_recording_policy to hc_app;
grant update(source_id,revision,updated_at) on hc.utility_p1_source to hc_app;
