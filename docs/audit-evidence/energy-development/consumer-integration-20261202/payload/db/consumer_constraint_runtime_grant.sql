-- Explicit, release-owner-only follow-up to consumer_constraint_drafts.sql.
-- Does not change the grants or ownership of existing domain tables.
revoke all on hc.energy_consumer_constraint_revision from hc_app;
grant select,insert on hc.energy_consumer_constraint_revision to hc_app;
