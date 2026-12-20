export const draftSchema = 'hc.energy.consumer.constraints.draft.v1';
// Every unknown stays empty/null. Units and timezone requirements are explicit.
export const constraintFields = [
  ['power.basis', 'Teljesítmény alapja', 'basis'],
  ['power.watts', 'Teljesítmény (W)', 'decimal'],
  ['power.uncertainty_w', 'Bizonytalanság (±W)', 'decimal'],
  ['timing.min_on_seconds', 'Minimális bekapcsolási idő (mp)', 'integer'],
  ['timing.max_on_seconds', 'Maximális bekapcsolási idő (mp)', 'integer'],
  ['timing.min_off_seconds', 'Minimális kikapcsolási idő (mp)', 'integer'],
  ['timing.max_off_seconds', 'Maximális kikapcsolási idő (mp)', 'integer'],
  ['timing.required_run_seconds', 'Szükséges futásidő (mp)', 'integer'],
  ['timing.earliest_start', 'Legkorábbi indítás (ISO idő, időzónával)', 'timestamp'],
  ['timing.deadline', 'Befejezési határidő (ISO idő, időzónával)', 'timestamp'],
  ['control.can_start', 'Indítható', 'boolean'],
  ['control.can_stop', 'Leállítható', 'boolean'],
  ['control.interruptible', 'Megszakítható', 'boolean'],
  ['control.ack_timeout_seconds', 'Visszaigazolás időkorlátja (mp)', 'integer'],
  ['priority', 'Prioritás (0–100)', 'integer'],
  ['comfort_note', 'Komfortfeltételek megjegyzése', 'text'],
  ['safety_note', 'Biztonsági feltételek megjegyzése', 'text'],
];
const get = (document, path) => path.split('.').reduce((value, key) => value?.[key], document);
export function emptyValues() {
  return Object.fromEntries(constraintFields.map(([path]) => [path, path === 'power.basis' ? 'unknown' : '']));
}
export function valuesFromDocument(document) {
  return Object.fromEntries(constraintFields.map(([path]) => [path,
    get(document, path) === null ? '' : String(get(document, path))]));
}
export function documentFromValues(values) {
  const document = { schema: draftSchema, power: {}, timing: {}, control: {} };
  for (const [path, label, type] of constraintFields) {
    const raw = values[path];
    if (typeof raw !== 'string') throw new Error(`${label}: hibás érték.`);
    let value = raw.trim() === '' ? null : raw;
    if (value !== null && ['integer', 'decimal'].includes(type)) {
      if (!(type === 'integer' ? /^\d+$/ : /^\d+(\.\d+)?$/).test(raw) || !Number.isFinite(Number(raw)))
        throw new Error(`${label}: nemnegatív szám szükséges.`);
      value = Number(raw);
      if (type === 'integer' && !Number.isSafeInteger(value)) throw new Error(`${label}: túl nagy szám.`);
    }
    if (type === 'boolean' && value !== null) {
      if (!['true', 'false'].includes(value)) throw new Error(`${label}: hibás választás.`);
      value = value === 'true';
    }
    if (type === 'basis' && !['unknown', 'measured', 'estimated'].includes(value)) throw new Error(`${label}: hibás választás.`);
    if (type === 'timestamp' && value !== null
        && (!/T.*(Z|[+-]\d{2}:\d{2})$/.test(value) || !Number.isFinite(Date.parse(value))))
      throw new Error(`${label}: például 2026-12-02T14:00:00+01:00 formátum szükséges.`);
    const keys = path.split('.');
    if (keys.length === 2) document[keys[0]][keys[1]] = value;
    else document[path] = value;
  }
  return document;
}
export function editorRecord(record, entityId) {
  if (!record || record.entity_id !== entityId || !Number.isSafeInteger(record.revision) || record.revision < 1
      || record.state !== 'draft' || record.energy_control_approved !== false || record.can_issue_energy_commands !== false
      || !/^[0-9a-f]{64}$/.test(record.document_sha256) || record.document?.schema !== draftSchema
      || typeof record.actor !== 'string' || typeof record.reason !== 'string' || typeof record.created_at !== 'string')
    throw new Error('A mentett tervezet válasza hibás.');
  const values = valuesFromDocument(record.document);
  // Missing/ill-typed values must not silently become empty or editable defaults.
  const rebuilt = documentFromValues(values);
  for (const [path] of constraintFields)
    if (get(rebuilt, path) !== get(record.document, path)) throw new Error('A mentett tervezet mezői hibásak.');
  return record;
}
const messages = {
  not_switchable: 'Az eszköz nem kapcsolható; csak mérésre használható.',
  command_path_unavailable: 'Nincs támogatott kapcsolási út.',
  deployment_restricted: 'A telepítési szabály tiltja a kapcsolást.',
  domain_automation_active: 'Meglévő domainautomatika működik; külön összehangolás kell.',
  domain_window_requires_review: 'A domain időablakát külön ellenőrizni kell.',
  domain_bounds_conflict: 'A domain és a tervezet időkorlátai ellentmondanak.',
  domain_policy_invalid: 'A domain időkorlátja nem értelmezhető.',
  inventory_unavailable: 'Az eszköz képességleltára nem érhető el.',
  inventory_conditions_unrecognized: 'A leltár további, még nem értelmezett korlátozást tartalmaz.',
  state_unavailable: 'Nincs igazolt eszközállapot és kézi felülbírálási adat.',
  state_stale_or_invalid: 'Az eszközállapot elavult vagy hibás.',
  draft_constraints_incomplete: 'A szükséges tervezeti korlátok hiányosak.',
  manual_override_active: 'Kézi felülbírálás van érvényben.',
  already_running: 'Az eszköz már működik; az új indítás nem ellenőrizhető.',
  start_in_past: 'A tervezett indítás már elmúlt.',
  start_not_allowed: 'A tervezet nem enged indítást.', stop_not_allowed: 'A tervezet nem enged leállítást.',
  before_earliest_start: 'Az indítás túl korai.', after_deadline: 'A futás túllépné a határidőt.',
  required_run_mismatch: 'A futásidő eltér a szükséges futásidőtől.',
  run_too_short: 'A bekapcsolási idő túl rövid.', run_too_long: 'A bekapcsolási idő túl hosszú.',
  off_too_short: 'A megelőző kikapcsolási idő túl rövid.', off_too_long: 'A kikapcsolási idő túl hosszú lenne.',
  off_interval_uncertain: 'A megfigyelt kapcsolási idő bizonytalansága miatt az állásidő nem igazolható.',
};
export const simulationReason = code => messages[code] || 'Ismeretlen ellenőrzési feltétel; az eredmény nem használható.';
export const simulationExpired = (received, now) => !Number.isFinite(received) || !Number.isFinite(now)
  || now < received || now - received > 30000;
export function checkedSimulation(payload, entityId, revision, digest) {
  const s = payload?.simulation;
  if (payload?.ok !== true || payload.entity_id !== entityId || payload.revision !== revision
      || s?.schema !== 'hc.energy.consumer.simulation.v1' || s.draft_sha256 !== digest
      || !['feasible', 'blocked', 'insufficient_data'].includes(s.status)
      || s.scope !== 'single_contiguous_run_timing_and_capability'
      || !Array.isArray(s.reasons) || !Array.isArray(s.missing)
      || ![...s.reasons, ...s.missing].every(code => Object.hasOwn(messages, code))
      || s.status === 'feasible' && (s.reasons.length || s.missing.length)
      || s.status === 'blocked' && !s.reasons.length
      || s.status === 'insufficient_data' && (!s.missing.length || s.reasons.length)
      || !['energy_control_approved', 'can_issue_energy_commands', 'physical_balance_verified', 'comfort_and_safety_verified']
        .every(key => s[key] === false)) throw new Error('A szimuláció válasza nem ellenőrizhető.');
  return s;
}

export const planningField = path => path.startsWith('power.') || ['timing.required_run_seconds','timing.earliest_start','timing.deadline','comfort_note','safety_note'].includes(path);
export function planningValues(values){
 const result=emptyValues();
 for(const [path] of constraintFields)if(planningField(path)||path==='priority')result[path]=values[path];
 for(const key of ['can_start','can_stop','interruptible'])result['control.'+key]='false';
 return result;
}
