import { responseElapsedMs } from '../../observationClock.mjs';

const labels = {
  measurement_only: 'Csak mérés', switch_candidate: 'Kapcsolójelölt', unknown: 'Ismeretlen képesség',
  always_on: 'Folyamatos bekapcsolás', auto_climate: 'Klímaautomatika', scheduler_enabled: 'Időzített kapcsolás',
  energy_profile_not_approved: 'Energiaütemezéshez nincs jóváhagyva',
  safety_constraints_not_validated: 'A biztonságos működési korlátok még nincsenek ellenőrizve',
  no_switch_mapping: 'Nincs kapcsolási kötés', unsupported_command_adapter: 'Nincs támogatott kapcsolási út',
  deployment_restricted: 'A telepítési szabály tiltja a kapcsolást',
  existing_domain_automation: 'Meglévő automatika működik az eszközön',
};
export const profileLabel = code => Object.hasOwn(labels, code) ? labels[code] : 'Ismeretlen feltétel';
const bools = ['power_mapping', 'energy_mapping', 'electrical_measurement_mapping', 'switch_mapping',
  'switch_command_supported', 'energy_control_approved', 'constraints_complete', 'can_issue_energy_commands'];
const positiveId = value => Number.isSafeInteger(value) && value > 0;
const text = value => typeof value === 'string' || value === null;

export function consumerProfilesModel(data, now, error = '') {
  const empty = { state: 'unavailable', profiles: [], total: 0, measurementOnly: 0, switchCandidates: 0 };
  if (error || data?.ok !== true || data.schema !== 'hc.energy.consumer.inventory.v1'
      || data.complete !== true || data.read_only !== true || !Array.isArray(data.profiles)
      || data.profiles.length > 1000) return empty;
  const elapsed = responseElapsedMs(data, now);
  if (!Number.isFinite(elapsed)) return empty;
  if (elapsed > 60000) return { ...empty, state: 'stale' };
  const ids = new Set();
  for (const p of data.profiles) {
    if (!p || !positiveId(p.entity_id) || !positiveId(p.device_id) || ids.has(p.entity_id)
        || !['measurement_only', 'switch_candidate', 'unknown'].includes(p.kind)
        || p.capability_basis !== 'configured_metric_inventory'
        || !bools.every(key => typeof p[key] === 'boolean')
        || !text(p.name) || !text(p.location) || !text(p.platform)
        || !Array.isArray(p.existing_automation) || !p.existing_automation.every(v => typeof v === 'string')
        || !Array.isArray(p.exclusion_reasons) || !p.exclusion_reasons.every(v => typeof v === 'string')
        || !p.existing_policy || typeof p.existing_policy !== 'object'
        || p.energy_control_approved || p.constraints_complete || p.can_issue_energy_commands
        || p.switch_command_supported && !p.switch_mapping
        || (p.kind === 'switch_candidate') !== p.switch_mapping
        || p.kind === 'measurement_only' && !p.electrical_measurement_mapping) return empty;
    for (const key of ['min_on_minutes', 'max_on_minutes', 'min_off_minutes', 'max_off_minutes']) {
      const v = p.existing_policy[key];
      if (v !== null && (!Number.isSafeInteger(v) || v < 0)) return empty;
    }
    for (const key of ['window_start', 'window_end']) {
      const v = p.existing_policy[key];
      if (v !== null && (typeof v !== 'string' || !/^([01]\d|2[0-3]):[0-5]\d$/.test(v))) return empty;
    }
    ids.add(p.entity_id);
  }
  // Counts come from the validated rows, not a possibly inconsistent summary.
  return { state: 'ready', profiles: data.profiles, total: data.profiles.length,
    measurementOnly: data.profiles.filter(p => p.kind === 'measurement_only').length,
    switchCandidates: data.profiles.filter(p => p.kind === 'switch_candidate').length };
}

export function visibleProfiles(profiles, kind = 'all', search = '') {
  const query = search.trim().toLocaleLowerCase('hu');
  return profiles.filter(p => (kind === 'all' || p.kind === kind)
    && `${p.name || ''} ${p.location || ''}`.toLocaleLowerCase('hu').includes(query));
}

export function profileDuration(policy, direction) {
  const min = policy[`min_${direction}_minutes`], max = policy[`max_${direction}_minutes`];
  if (min === null && max === null) return 'Nincs beállítva';
  if (min === null) return `Legfeljebb ${max} perc`;
  if (max === null) return `Legalább ${min} perc`;
  return `${min}–${max} perc`;
}
