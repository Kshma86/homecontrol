import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { markObservationReceived } from '../src/observationClock.mjs';
import { consumerProfilesModel, profileDuration, profileLabel, visibleProfiles } from '../src/features/powerWall/consumerProfilesModel.mjs';
const fixture = JSON.parse(fs.readFileSync(new URL('./fixtures/consumer_profiles_v1.json', import.meta.url)));
function data() { const d = structuredClone(fixture); markObservationReceived(d, 0, 100); return d; }
test('meter and switch candidate remain separate and unapproved', () => {
  const m = consumerProfilesModel(data(), 100);
  assert.equal(m.state, 'ready'); assert.equal(m.measurementOnly, 1); assert.equal(m.switchCandidates, 1);
  assert.equal(m.profiles[0].switch_mapping, false);
  assert.ok(m.profiles.every(p => !p.can_issue_energy_commands));
});
test('network failure hides a previous successful inventory', () => {
  assert.deepEqual(consumerProfilesModel(data(), 100, 'offline').profiles, []);
});
test('request duration and local expiry cannot rejuvenate the inventory', () => {
  const d = data(); assert.equal(consumerProfilesModel(d, 60000).state, 'ready');
  assert.equal(consumerProfilesModel(d, 60001).state, 'stale');
  const slow = structuredClone(fixture); markObservationReceived(slow, 0, 61000);
  assert.equal(consumerProfilesModel(slow, 61000).state, 'stale');
  assert.equal(consumerProfilesModel(structuredClone(fixture), 100).state, 'unavailable');
});
test('wrong or incomplete contracts do not expose partial profiles', () => {
  for (const change of [{ok:false},{schema:'v2'},{complete:false},{read_only:false},{profiles:null}]) {
    const d = data(); Object.assign(d, change); assert.equal(consumerProfilesModel(d,100).state,'unavailable');
  }
});
test('duplicate identities and malformed capability flags are rejected', () => {
  for (const mutate of [d => d.profiles.push(d.profiles[0]), d => d.profiles[0].entity_id = true,
    d => d.profiles[0].power_mapping = 1, d => d.profiles[0].switch_command_supported = true,
    d => d.profiles[0].kind = 'switch_candidate']) {
    const d = data(); mutate(d); assert.equal(consumerProfilesModel(d,100).state,'unavailable');
  }
});
test('future approval flags cannot silently enable or mislabel the v1 view', () => {
  for (const key of ['energy_control_approved','constraints_complete','can_issue_energy_commands']) {
    const d=data();d.profiles[0][key]=true;assert.equal(consumerProfilesModel(d,100).state,'unavailable');
  }
});
test('counts use validated rows and empty inventories stay empty', () => {
  const d=data();d.summary.total=999;assert.equal(consumerProfilesModel(d,100).total,2);
  d.profiles=[];assert.equal(consumerProfilesModel(d,100).state,'ready');assert.equal(consumerProfilesModel(d,100).total,0);
});
test('filter and Hungarian name or location search combine without changing the source', () => {
  const profiles=data().profiles;
  assert.equal(visibleProfiles(profiles,'measurement_only',' KAZÁN ').length,1);
  assert.equal(visibleProfiles(profiles,'switch_candidate','Kert').length,1);
  assert.equal(visibleProfiles(profiles,'measurement_only','Kert').length,0);
  assert.equal(profiles.length,2);
});
test('missing durations and measured zero limits remain distinct', () => {
  const p={min_on_minutes:null,max_on_minutes:null};assert.equal(profileDuration(p,'on'),'Nincs beállítva');
  p.min_on_minutes=0;assert.equal(profileDuration(p,'on'),'Legalább 0 perc');
  p.max_on_minutes=35;assert.equal(profileDuration(p,'on'),'0–35 perc');
  p.min_on_minutes=null;assert.equal(profileDuration(p,'on'),'Legfeljebb 35 perc');
});
test('invalid configured times and durations are not displayed as working limits', () => {
  for (const change of [{window_start:'25:00'},{window_end:'bad'},{min_on_minutes:-1},{max_off_minutes:NaN}]) {
    const d=data();Object.assign(d.profiles[1].existing_policy,change);assert.equal(consumerProfilesModel(d,100).state,'unavailable');
  }
});
test('unknown reason codes have a plain fallback instead of prototype properties', () => {
  assert.equal(profileLabel('constructor'),'Ismeretlen feltétel');
  assert.equal(profileLabel('future_reason'),'Ismeretlen feltétel');
});
