import React, { useEffect, useRef, useState } from 'react';
import { api } from '../../apiClient';
import { requestUuid } from '../utility/energyCostModel.mjs';
import { checkedSimulation, constraintFields, documentFromValues, editorRecord,
  emptyValues, planningField, planningValues, simulationReason, simulationExpired, valuesFromDocument } from './consumerConstraintModel.mjs';

export default function ConsumerConstraintEditor({ entityId, request = api, planningOnly = false }) {
  const [values, setValues] = useState(emptyValues);
  const [record, setRecord] = useState(null);
  const [history, setHistory] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [reason, setReason] = useState('');
  const [start, setStart] = useState('');
  const [run, setRun] = useState('');
  const [simulation, setSimulation] = useState(null);
  const key = useRef(null); const generation = useRef(0); const active = useRef(null);
  const lock = useRef(false);
  const received = useRef(null);
  const path = `/api/power-wall/consumer-profiles/${entityId}/constraints`;

  async function perform(action) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError(''); setMessage(''); setSimulation(null);
    const token = ++generation.current; const controller = new AbortController(); active.current = controller;
    try { await action(async (url, options = {}) => request(url, { cache: 'no-store', credentials: 'same-origin',
      timeoutMs: 15000, skipContextRefresh: true, signal: controller.signal,
      headers: { 'Content-Type': 'application/json', 'X-HC-Constraint-Editor': '1' }, ...options }),
      () => token === generation.current);
    } catch (problem) {
      if (token === generation.current) setError(problem.payload?.error === 'revision_conflict'
        ? 'A tervezet közben megváltozott. A helyi mezők megmaradtak; az új verzióhoz töltsd újra.'
        : problem.payload?.error === 'operator_required' ? 'A szerkesztéshez kezelői hozzáférés szükséges.'
        : problem.payload?.error ? 'Az ellenőrzés vagy mentés sikertelen. Ellenőrizd a mezőket és a hozzáférést.'
        : problem.name === 'AbortError' || problem.name === 'TimeoutError'
          ? 'A kérés megszakadt. A mentés azonos kérésként újrapróbálható.'
          : problem.message || 'A művelet nem sikerült.');
    } finally {
      if (token === generation.current) { lock.current = false; setBusy(false); }
    }
  }
  function load() {
    return perform(async (send, current) => {
      const data = await send(path);
      if (!current()) return;
      if (data?.ok !== true || data.schema !== 'hc.energy.consumer.editor.v1' || data.entity_id !== entityId
          || !Array.isArray(data.history?.revisions)) throw new Error('A tervezet nem tölthető be.');
      const latest = data.latest === null ? null : editorRecord(data.latest, entityId);
      const rows = data.history.revisions.map(row => editorRecord(row, entityId));
      setRecord(latest); setValues(latest ? valuesFromDocument(latest.document) : emptyValues());
      setHistory(rows); setLoaded(true); setDirty(false); setReason(''); key.current = null;
    });
  }
  useEffect(() => {
    load();
    return () => { ++generation.current; active.current?.abort(); lock.current = false; };
  }, [entityId]);
  useEffect(() => {
    if (!simulation) return;
    const timer = window.setInterval(() => {
      if (simulationExpired(received.current, performance.now())) {
        setSimulation(null); setMessage('Az ellenőrzés elévült; futtasd újra a szimulációt.');
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [simulation]);

  function edit(path, value) {
    setValues(old => ({ ...old, [path]: value })); setDirty(true); setSimulation(null);
    setMessage(''); key.current = null;
  }
  function save() {
    perform(async (send, current) => {
      const document = documentFromValues(planningOnly?planningValues(values):values);
      if (!reason.trim()) throw new Error('Adj meg módosítási indokot.');
      key.current ||= requestUuid();
      const data = await send(path, { method: 'POST', body: JSON.stringify({
        expected_revision: record?.revision || 0, document, reason, request_id: key.current }) });
      if (!current()) return;
      if (data?.ok !== true || data.entity_id !== entityId) throw new Error('A mentési nyugta hibás.');
      const saved = editorRecord(data.latest, entityId);
      setRecord(saved); setValues(valuesFromDocument(saved.document)); setDirty(false);
      setHistory(rows => [saved, ...rows.filter(row => row.revision !== saved.revision)].slice(0,20));
      setReason(''); key.current = null; setMessage(`A(z) ${saved.revision}. tervezetverzió mentve.`);
    });
  }
  function simulate() {
    perform(async (send, current) => {
      if (!/^\d+$/.test(run) || !Number.isSafeInteger(Number(run))) throw new Error('A szimuláció futásideje egész másodperc legyen.');
      const data = await send(path + '/simulate', { method: 'POST', body: JSON.stringify({
        revision: record.revision, proposal: { start_at: start, run_seconds: Number(run) } }) });
      if (current()) {
        received.current = performance.now();
        setSimulation(checkedSimulation(data, entityId, record.revision, record.document_sha256));
      }
    });
  }
  return <section className="consumer-constraint-editor" aria-label="Fogyasztói korláttervezet">
    <h5>{planningOnly?'Energiatervezési adatok':'Korláttervezet'}</h5>
    <p>{planningOnly?'A számításhoz a teljesítménybecslés, a feladat futásideje és időablaka szükséges. A mentés nem ad kapcsolási engedélyt; az eszköz maradhat bekapcsolva.':'A mentés tervezetet készít. A szimuláció egyetlen futás időzítését és kapcsolási képességét vizsgálja; automatikus vezérlést nem indít.'}</p>
    <button className="btn" type="button" disabled={busy} onClick={() => {
      if (!dirty || window.confirm('Az újratöltés eldobja a helyi módosításokat. Folytatod?')) load();
    }}>Tervezet újratöltése</button>
    {error && <p role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
    {!loaded ? <p role="status">{busy ? 'Tervezet betöltése…' : 'A tervezet nem érhető el.'}</p> : <>
      <p>Mentett verzió: {record?.revision || 'még nincs'}{dirty ? ' · Helyi módosítások' : ''}</p>
      <p>Az üres mező ismeretlent jelent. Az időpontokhoz add meg az időzónát, például +01:00 vagy Z. Az időtartamok másodpercben értendők.</p>
      <fieldset disabled={busy}><legend>Működési korlátok</legend>
        <div className="consumer-constraint-fields">{constraintFields.filter(([path])=>!planningOnly||planningField(path)).map(([path, label, type]) => <label key={path}>{label}
          {type === 'boolean' || type === 'basis' ? <select aria-label={label} value={values[path]} onChange={event => edit(path,event.target.value)}>
            {type === 'boolean' ? <><option value="">Ismeretlen</option><option value="true">Igen</option><option value="false">Nem</option></>
              : <><option value="unknown">Ismeretlen</option><option value="measured">Mért profiladat</option><option value="estimated">Becsült profiladat</option></>}
          </select> : type === 'text' ? <textarea aria-label={label} rows="2" maxLength={2000} value={values[path]} onChange={event => edit(path,event.target.value)} />
            : <input aria-label={label} inputMode={['integer','decimal'].includes(type) ? 'decimal' : 'text'}
              value={values[path]} onChange={event => edit(path,event.target.value)} />}
        </label>)}</div>
        <label>Módosítás indoka<input aria-label="Módosítás indoka" maxLength={500} value={reason}
          onChange={event => { setReason(event.target.value); key.current = null; }} /></label>
        <button className="btn" type="button" disabled={!dirty || !reason.trim()} onClick={save}>Tervezet mentése</button>
      </fieldset>
      {!planningOnly&&<fieldset disabled={busy || dirty || !record}><legend>Csak szimuláció</legend>
        <label>Tervezett indítás (ISO idő, időzónával)<input aria-label="Tervezett indítás" value={start}
          onChange={event => { setStart(event.target.value); setSimulation(null); }} /></label>
        <label>Tervezett futásidő (mp)<input aria-label="Tervezett futásidő" inputMode="numeric" value={run}
          onChange={event => { setRun(event.target.value); setSimulation(null); }} /></label>
        <button className="btn" type="button" disabled={!start || !run} onClick={simulate}>Időzítés ellenőrzése</button>
      </fieldset>}
      {(dirty || !record) && <p>{planningOnly?'Az összehasonlításhoz előbb mentsd a tervezetet.':'Az ellenőrzéshez előbb mentsd a tervezetet.'}</p>}
      {simulation && <div role="status" className="consumer-constraint-result">
        <strong>{simulation.status === 'feasible' ? 'Az időzítés a vizsgált korlátokkal teljesíthető.'
          : simulation.status === 'blocked' ? 'A terv nem teljesíthető.' : 'Nincs elég adat az ellenőrzéshez.'}</strong>
        <ul>{[...simulation.reasons, ...simulation.missing].map(code => <li key={code}>{simulationReason(code)}</li>)}</ul>
        <p>Vizsgált tervezet: {record.revision}. verzió. Ez nem igazol fizikai energiamérleget, komfortot vagy biztonságot, és nem ad kapcsolási engedélyt.</p>
      </div>}
      <details><summary>Legutóbbi tervezetverziók ({history.length})</summary>
        <ol>{history.map(row => <li key={row.revision}>{row.revision}. verzió · {row.actor} · {row.reason} · {row.created_at}</li>)}</ol>
        {history.length === 20 && <p>A legutóbbi 20 verzió látható.</p>}
      </details>
    </>}
  </section>;
}
