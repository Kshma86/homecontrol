import React, { useEffect, useState } from 'react';
import { usePolledContext } from '../../apiClient';
import { consumerProfilesModel, profileDuration, profileLabel, visibleProfiles } from './consumerProfilesModel.mjs';
import ConsumerConstraintEditor from './ConsumerConstraintEditor';

function ConstraintPanel({ entityId }) {
  const [open, setOpen] = useState(false);
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Korláttervezet szerkesztése és szimuláció</summary>
    {open && <ConsumerConstraintEditor key={entityId} entityId={entityId} />}
  </details>;
}

export function ConsumerProfilesContent({ data, error = '', now, loading = false, refresh,
  kind = 'all', search = '', onKind = () => {}, onSearch = () => {} }) {
  const model = consumerProfilesModel(data, now, error);
  const rows = visibleProfiles(model.profiles, kind, search);
  const editor = data?.constraint_editor;
  const editing = editor?.schema === 'hc.energy.consumer.editor.capability.v1'
    && editor.available === true && ['legacy_shared', 'trusted_callback'].includes(editor.mode);
  return <section aria-label="Fogyasztóprofilok" className="consumer-profiles-content">
    <div className="consumer-profiles-toolbar">
      <h3>Fogyasztóprofilok</h3>
      <button type="button" className="btn" disabled={loading} onClick={() => refresh?.()}>
        {loading ? 'Frissítés…' : 'Profilok frissítése'}
      </button>
    </div>
    {model.state !== 'ready' ? <p role="status">{loading && !data ? 'Profilok betöltése…'
      : model.state === 'stale' ? 'A profillista elavult. Frissítsd a listát.'
      : 'A profillista most nem érhető el. Próbáld újra a frissítést.'}</p> : <>
      <p className="consumer-profiles-summary">{model.total} eszköz · {model.measurementOnly} csak mérő · {model.switchCandidates} kapcsolójelölt</p>
      <p>A képességek a HC beállításaiból származnak. A kapcsolójelölt külön ellenőrzést és jóváhagyást igényel az energiaütemezéshez.</p>
      {editing && editor.mode === 'legacy_shared' && <p>Közös HC-kezelői mód: a tervezetmentések közös kezelőnéven szerepelnek. A mentés nem egyéni jóváhagyás.</p>}
      <div className="consumer-profiles-filters">
        <label>Eszköztípus<select aria-label="Eszköztípus" value={kind} onChange={event => onKind(event.target.value)}>
          <option value="all">Minden eszköz</option><option value="measurement_only">Csak mérők</option>
          <option value="switch_candidate">Kapcsolójelöltek</option><option value="unknown">Ismeretlen képesség</option>
        </select></label>
        <label>Keresés név vagy hely szerint<input aria-label="Keresés név vagy hely szerint" type="search" value={search} onChange={event => onSearch(event.target.value)} /></label>
      </div>
      <p role="status">{rows.length} megjelenített profil</p>
      {rows.length === 0 ? <p>{model.total ? 'Nincs a szűrésnek megfelelő eszköz.' : 'Még nincs fogyasztóprofil a leltárban.'}</p>
        : <ul className="consumer-profile-list">{rows.map(p => <li key={p.entity_id}>
          <article className="consumer-profile" aria-label={p.name || `Eszköz ${p.entity_id}`}>
            <h4>{p.name || `Eszköz ${p.entity_id}`}</h4>
            <p>{p.location || 'Hely nincs megadva'} · {profileLabel(p.kind)}</p>
            <dl>
              <div><dt>Teljesítménymérés</dt><dd>{p.power_mapping ? 'Beállítva' : 'Nincs beállítva'}</dd></div>
              <div><dt>Energiamérés</dt><dd>{p.energy_mapping ? 'Beállítva' : 'Nincs beállítva'}</dd></div>
              <div><dt>Kapcsolási út</dt><dd>{p.switch_command_supported ? 'Támogatott' : 'Nem elérhető'}</dd></div>
              <div><dt>Meglévő automatika</dt><dd>{p.existing_automation.length ? p.existing_automation.map(profileLabel).join(' · ') : 'Nincs bekapcsolva'}</dd></div>
              {p.existing_automation.includes('scheduler_enabled') && <>
                <div><dt>Időablak</dt><dd>{p.existing_policy.window_start && p.existing_policy.window_end
                  ? `${p.existing_policy.window_start}–${p.existing_policy.window_end}` : 'Nincs beállítva'}</dd></div>
                <div><dt>Bekapcsolva töltött idő</dt><dd>{profileDuration(p.existing_policy, 'on')}</dd></div>
                <div><dt>Kikapcsolva töltött idő</dt><dd>{profileDuration(p.existing_policy, 'off')}</dd></div>
              </>}
            </dl>
            <p className="consumer-profile-approval">Energiaütemezéshez nincs jóváhagyva</p>
            <ul className="consumer-profile-reasons">{p.exclusion_reasons
              .filter(reason => reason !== 'energy_profile_not_approved')
              .map((reason, i) => <li key={`${reason}:${i}`}>{profileLabel(reason)}</li>)}</ul>
            {editing && <ConstraintPanel entityId={p.entity_id} />}
          </article>
        </li>)}</ul>}
    </>}
  </section>;
}

function ConsumerProfilesReader() {
  const { data, error, loading, refresh } = usePolledContext('/api/power-wall/consumer-profiles', { intervalMs: 30000 });
  const [kind, setKind] = useState('all');
  const [search, setSearch] = useState('');
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => tick(v => v + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return <ConsumerProfilesContent data={data} error={error} loading={loading} refresh={refresh}
    now={performance.now()} kind={kind} search={search} onKind={setKind} onSearch={setSearch} />;
}

export default function ConsumerProfiles() {
  const [open, setOpen] = useState(false);
  return <details className="consumer-profiles" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Fogyasztóprofilok megnyitása</summary>
    {open && <ConsumerProfilesReader />}
  </details>;
}
