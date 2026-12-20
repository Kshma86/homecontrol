import { useEffect, useRef, useState } from "react";
import { CalendarDays, ChevronDown, Flame, Gauge, Pencil, Plus, RefreshCw, Save, Trash2, X, Zap } from "lucide-react";
import { api } from "../../apiClient";
import { StatBarChartPanel } from "../../chartPrimitives";
import { Card, IconButton, Table } from "../../uiPrimitives";
import { announceUtilityChange, budapestToday, historyRows, meterDraft, quantity, readingDraft } from "./utilityModel.mjs";
import UtilityP1 from "./UtilityP1";
import GrowattProductionTile from "./GrowattProductionTile";
import EnergyHistory from "../powerWall/EnergyHistory";
import EnergyCost from "./EnergyCost";
import EnergyWorkbench from "./EnergyWorkbench";

export function MeterForm({ meter, onSave, onCancel, busy, embedded = false }) {
  const [draft, setDraft] = useState(() => meter ? { ...meter } : meterDraft());
  function field(key, value) { setDraft((old) => ({ ...old, [key]: value })); }
  const Heading = embedded ? "h3" : "h2";
  return <form className={`${embedded ? "utility-embedded-section" : "panel"} utility-form`} onSubmit={(event) => { event.preventDefault(); onSave(draft); }}>
    <div className="panel-head"><Heading>{meter ? "Mérő beállításai" : "Új mérő / regiszter"}</Heading></div>
    <fieldset disabled={busy}>
      <div className="utility-form-grid">
        <label>Név<input required maxLength={100} value={draft.name} onChange={(e) => field("name", e.target.value)} /></label>
        <label>Típus<select value={draft.kind} disabled={Boolean(meter?.readings.length)} onChange={(e) => setDraft((old) => ({ ...old, kind: e.target.value, dual_register: e.target.value === "electricity" }))}>
          <option value="electricity">Villany · kWh</option><option value="gas">Gáz · m³</option>
        </select></label>
        {draft.kind === "electricity" && <label className="utility-checkbox"><input type="checkbox" checked={Boolean(draft.dual_register)} disabled={meter?.readings.some((row) => row.export_value != null)} onChange={(e) => field("dual_register", e.target.checked)} />Kétirányú mérő: 1.8.0 + 2.8.0</label>}
        <label>Regiszter / tarifa<input maxLength={60} placeholder="Pl. vételezés, visszatáplálás, H tarifa" value={draft.register} onChange={(e) => field("register", e.target.value)} /></label>
        <label>Aktuális gyári szám (opcionális)<input maxLength={100} value={draft.serial} onChange={(e) => field("serial", e.target.value)} /></label>
        <label>Elszámolási év kezdőhónapja<select value={draft.billing_month} onChange={(e) => field("billing_month", Number(e.target.value))}>
          {Array.from({ length: 12 }, (_, i) => <option key={i} value={i + 1}>{i + 1}. hónap</option>)}
        </select></label>
        <label>Elszámolási év kezdőnapja<input type="number" required min="1" max="31" value={draft.billing_day} onChange={(e) => field("billing_day", e.target.value)} /></label>
        <label>Havi emlékeztető napja<input type="number" required min="1" max="31" value={draft.reminder_day} onChange={(e) => field("reminder_day", e.target.value)} /></label>
        <label className="utility-checkbox"><input type="checkbox" checked={draft.reminder_enabled} onChange={(e) => field("reminder_enabled", e.target.checked)} />Emlékeztető bekapcsolva</label>
      </div>
      <p className="utility-help">Az emlékeztető minden fülön látható, amíg nincs rögzítve az esedékes leolvasás.{draft.kind === "gas" && " A gázóra jelzése a megadott napon reggel 6:00-kor indul, budapesti idő szerint."} Rövidebb hónapban a hónap utolsó napján esedékes. A február 29-i évforduló nem szökőévben február 28-ra esik.</p>
      <div className="utility-actions"><IconButton type="submit" icon={Save}>{busy ? "Mentés…" : "Beállítások mentése"}</IconButton><IconButton type="button" icon={X} onClick={onCancel}>Mégse</IconButton></div>
    </fieldset>
  </form>;
}

export function ReadingForm({ meter, today, editing, onSave, onCancel, busy, title = "Óraállás rögzítése", embedded = false }) {
  const [draft, setDraft] = useState(() => editing ? { ...readingDraft(today), ...editing,
    export_value: editing.export_value ?? "", previous_final_value: editing.previous_final_value ?? "",
    previous_final_export_value: editing.previous_final_export_value ?? "" } : readingDraft(today));
  function field(key, value) { setDraft((old) => ({ ...old, [key]: value })); }
  const previous = meter.readings.at(-1);
  const dual = meter.kind === "electricity" && meter.dual_register;
  const Heading = embedded ? "h3" : "h2";
  return <form className={`${embedded ? "utility-embedded-section" : "panel"} utility-form`} onSubmit={(event) => { event.preventDefault(); onSave(draft); }}>
    <div className="panel-head"><Heading>{editing ? "Leolvasás javítása" : title}</Heading><span>{meter.name} · {meter.unit}</span></div>
    <fieldset disabled={busy}>
      {previous && <p className="utility-help">Legutóbbi állás: <strong>{dual ? "1.8.0: " : ""}{quantity(previous.value, meter.unit)}{dual ? ` · 2.8.0: ${quantity(previous.export_value, meter.unit)}` : ""}</strong> · {previous.read_on}</p>}
      <div className={`utility-form-grid ${dual ? "utility-electricity-row" : ""}`}>
        <label>{dual ? "1.8.0 – Vételezés" : draft.is_replacement ? "Új mérő induló állása" : "Óraállás"} ({meter.unit})<input name="value" type="text" inputMode="decimal" required maxLength={24} placeholder="0,000" value={draft.value} onChange={(e) => field("value", e.target.value)} /></label>
        {dual && <label>2.8.0 – Visszatáplálás (kWh)<input name="export_value" type="text" inputMode="decimal" required maxLength={24} placeholder="0,000" value={draft.export_value} onChange={(e) => field("export_value", e.target.value)} /></label>}
        <label>Leolvasás dátuma<input name="read_on" type="date" required min="1901-01-01" max={today} value={draft.read_on} onChange={(e) => field("read_on", e.target.value)} /></label>
      </div>
      {dual && <p className="utility-help">A mérő kijelzőjén az 1.8.0 és a 2.8.0 kódhoz tartozó összesített kWh-állást írd be. A két érték közös dátummal, egyszerre mentődik.</p>}
      <div className="utility-form-grid utility-reading-details">
        <label className="utility-checkbox"><input type="checkbox" checked={draft.is_replacement} onChange={(e) => field("is_replacement", e.target.checked)} />Ezen a napon óracsere történt</label>
        {draft.is_replacement && <label>Régi mérő záró állása {dual ? "– 1.8.0 " : ""}({meter.unit})<input type="text" inputMode="decimal" required maxLength={24} value={draft.previous_final_value} onChange={(e) => field("previous_final_value", e.target.value)} /></label>}
        {draft.is_replacement && dual && <label>Régi mérő záró állása – 2.8.0 (kWh)<input type="text" inputMode="decimal" required maxLength={24} value={draft.previous_final_export_value} onChange={(e) => field("previous_final_export_value", e.target.value)} /></label>}
        <label className="utility-wide">Megjegyzés (opcionális)<textarea rows="2" maxLength={2000} value={draft.note} onChange={(e) => field("note", e.target.value)} /></label>
      </div>
      {draft.is_replacement && <p className="utility-help">A felső sorba az új mérő induló állását írd. A régi mérő záró állásából számoljuk a csere előtti fogyasztást. A dátum az óracsere napja legyen.</p>}
      <div className="utility-actions"><IconButton type="submit" icon={Save}>{busy ? "Mentés…" : editing ? "Javítás mentése" : "Óraállás mentése"}</IconButton>{editing && <IconButton type="button" icon={X} onClick={onCancel}>Mégse</IconButton>}</div>
    </fieldset>
  </form>;
}

export function ReadingForms({ meters, today, editing, versions = {}, onSave, onCancel, busy, formRefs, embedded = false }) {
  const ordered = [...meters.filter((item) => item.kind === "electricity"), ...meters.filter((item) => item.kind === "gas")];
  return <div className="utility-reading-forms">
    {ordered.map((item) => {
      const activeEditing = editing?.meter_id === item.id ? editing : null;
      return <div key={item.id} ref={(node) => { if (formRefs) formRefs.current[item.id] = node; }}>
        <ReadingForm key={`${item.id}-${activeEditing?.id || "new"}-${versions[item.id] || 0}`}
          title={item.kind === "gas" ? "Gázóra rögzítése" : "Villanyóra rögzítése"}
          meter={item} today={today} editing={activeEditing} busy={busy} embedded={embedded}
          onCancel={onCancel} onSave={(draft) => onSave(item, draft, activeEditing)} />
      </div>;
    })}
  </div>;
}

export function ConsumptionChart({ rows, unit, title, summary }) {
  const chartRows = rows.map((row) => ({ ...row, day: `${row.month}-01`,
    title: `${row.month}: ${row.estimated ? "≈ " : ""}${quantity(row.value, unit)} · ${row.covered_days} nap mért lefedettség` }));
  return <StatBarChartPanel title={title} summary={summary} rows={chartRows} valueKey="value" unit={unit} preserveMissing
    labelFormatter={(row) => `${row.month.slice(5)}/${row.month.slice(2, 4)}`} renderTooltip={(row) => <>
      <strong>{row.estimated ? "≈ " : ""}{quantity(row.value, unit)}</strong>
      <span>{row.month}</span><span>{row.covered_days} nap mért lefedettség{row.estimated ? " · becsült havi bontás" : ""}</span>
    </>}>
    {!rows.some((row) => row.value !== null) ? <div className="chart-empty">A fogyasztási grafikonhoz legalább két leolvasás szükséges.</div> : null}
  </StatBarChartPanel>;
}

export function GasConsumptionChart({ meter }) {
  const rows = [...(meter.intervals || [])].sort((left, right) => left.start.localeCompare(right.start));
  const latest = rows.at(-1);
  const chartRows = rows.map((row) => ({ ...row, day: row.end,
    title: `${row.start} → ${row.end}: ${quantity(row.value, "m³")} · ${row.days} nap · ${quantity(row.daily_average, "m³/nap")}` }));
  return <section className="utility-gas-chart">
    <StatBarChartPanel title="Gázfogyasztás" summary={latest ? `${quantity(latest.value, "m³")} · ${latest.end}` : `${meter.name} · m³`}
      rows={chartRows} valueKey="value" unit="m³"
      renderTooltip={(row) => <>
        <strong>{quantity(row.value, "m³")}</strong><span>{row.start} → {row.end}</span>
        <span>{row.days} nap · {quantity(row.daily_average, "m³/nap")}</span>
      </>}>
      {!rows.length ? <div className="chart-empty">Legalább két gázleolvasás után jelenik meg a fogyasztás.</div> : null}
    </StatBarChartPanel>
    <p className="utility-help">Egy oszlop két leolvasás közötti tényleges fogyasztást mutat. Alul a záró leolvasás dátuma szerepel; rámutatva vagy koppintva az időszak részletei látszanak. A teljes rögzített előzmény látható.</p>
    {latest && <p className="utility-help">Legutóbb: {latest.start} → {latest.end} · <strong>{quantity(latest.value, "m³")}</strong> · {latest.days} nap · {quantity(latest.daily_average, "m³/nap")}</p>}
    <p className="utility-help">Eltérő hosszúságú időszakok összehasonlításához a m³/nap értéket nézd. A legutóbbi leolvasás utáni fogyasztást még nem ismerjük.</p>
  </section>;
}

export function ReadingHistory({ meters, visibleKinds, onToggle, onEdit, onDelete, pendingDelete, onConfirmDelete, onCancelDelete, busy, embedded = false }) {
  const rows = historyRows(meters, visibleKinds);
  const showExport = meters.some((item) => visibleKinds[item.kind] && item.dual_register);
  const Heading = embedded ? "h3" : "h2";
  return <section className={embedded ? "utility-embedded-section utility-reading-history" : "panel"}>
    <div className="panel-head"><Heading>Leolvasási előzmények</Heading><span>{rows.length} bejegyzés · teljes előzmény</span></div>
    <fieldset className="utility-history-filters" disabled={busy}>
      <legend>Mutatott mérők</legend>
      {meters.some((item) => item.kind === "electricity") && <label><input type="checkbox" checked={visibleKinds.electricity} onChange={(event) => onToggle("electricity", event.target.checked)} />Villany</label>}
      {meters.some((item) => item.kind === "gas") && <label><input type="checkbox" checked={visibleKinds.gas} onChange={(event) => onToggle("gas", event.target.checked)} />Gáz</label>}
    </fieldset>
    {pendingDelete && <div className="utility-reminder" role="alert">
      <div><strong>{pendingDelete.meter.name}: törlöd a {pendingDelete.reading.read_on} napi leolvasást?</strong><span>A fogyasztási statisztikák újraszámolódnak.</span></div>
      <button type="button" disabled={busy} onClick={onConfirmDelete}>Törlés</button>
      <button type="button" disabled={busy} onClick={onCancelDelete}>Mégse</button>
    </div>}
    {!rows.length ? <p className="chart-empty">{!visibleKinds.electricity && !visibleKinds.gas
      ? "Jelöld be a Villany vagy a Gáz mezőt az előzmények megjelenítéséhez."
      : "A kiválasztott mérőkhöz még nincs rögzített leolvasás."}</p> : <Table rows={rows} columns={[
      { key: "date", label: "Dátum", render: ({ reading }) => reading.read_on },
      { key: "meter", label: "Mérő", render: ({ meter }) => meter.name },
      { key: "value", label: "Óraállás", render: ({ meter, reading }) => <>{quantity(reading.value, meter.unit)}
        {meter.dual_register && <small className="utility-cell-note">1.8.0 – Vételezés</small>}
        {reading.is_replacement && <small className="utility-cell-note">Óracsere · régi záró: {quantity(reading.previous_final_value, meter.unit)}</small>}</> },
      ...(showExport ? [{ key: "export", label: "2.8.0 – Visszatáplálás", render: ({ meter, reading }) => meter.dual_register ? <>{quantity(reading.export_value, "kWh")}
        {reading.is_replacement && <small className="utility-cell-note">Óracsere · régi záró: {quantity(reading.previous_final_export_value, "kWh")}</small>}</> : "—" }] : []),
      { key: "consumption", label: "Előző leolvasás óta", render: ({ meter, interval }) => interval
        ? <>{quantity(interval.value, meter.unit)}<small className="utility-cell-note">{interval.days} nap · {quantity(interval.daily_average, `${meter.unit}/nap`)}</small></> : "Kezdőállás" },
      { key: "note", label: "Megjegyzés", render: ({ reading }) => reading.note || "—" },
      { key: "actions", label: "Műveletek", render: (row) => <div className="utility-actions">
        <IconButton type="button" icon={Pencil} disabled={busy} onClick={() => onEdit(row)}>Javítás</IconButton>
        <IconButton type="button" icon={Trash2} disabled={busy} onClick={() => onDelete(row)}>Törlés</IconButton>
      </div> },
    ]} />}
  </section>;
}

export default function Utility({ setToast }) {
  const [period, setPeriod] = useState("year");
  const [anchor, setAnchor] = useState(budapestToday);
  const [data, setData] = useState(null);
  const [selectedIds, setSelectedIds] = useState({});
  const [meterEditor, setMeterEditor] = useState(null);
  const [editing, setEditing] = useState(null);
  const [revision, setRevision] = useState(0);
  const [readingVersions, setReadingVersions] = useState({});
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [pendingDelete, setPendingDelete] = useState(null);
  const [historyKinds, setHistoryKinds] = useState({ electricity: true, gas: true });
  const saving = useRef(false);
  const formRefs = useRef({});
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api(`/api/utility?period=${period}&anchor=${encodeURIComponent(anchor)}`, { signal: controller.signal })
      .then((payload) => { if (!controller.signal.aborted) setData(payload); })
      .catch((err) => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [period, anchor, revision]);
  const meters = data?.meters || [];
  const today = data?.today || budapestToday();
  const gasMeters = meters.filter((item) => item.kind === "gas");
  const gasMeter = gasMeters.find((item) => item.id === selectedIds.gas) || gasMeters[0];

  async function mutate(path, method, body, after) {
    if (saving.current) return;
    saving.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await api(path, { method, ...(body ? { body: JSON.stringify(body) } : {}), skipContextRefresh: true });
      after?.(result);
      setRevision((old) => old + 1);
      announceUtilityChange();
      setToast?.("Utility adatok mentve");
    } catch (err) { setError(err.message); }
    finally { saving.current = false; setBusy(false); }
  }

  function selectMeter(id) {
    const kind = meters.find((item) => item.id === id)?.kind;
    setSelectedIds((old) => ({ ...old, [kind]: id }));
    setEditing(null);
    setMeterEditor(null);
    setPendingDelete(null);
  }

  function saveReading(formMeter, draft, activeEditing) {
    mutate(`/api/utility/meters/${formMeter.id}/readings${activeEditing ? `/${activeEditing.id}` : ""}`,
      activeEditing ? "PUT" : "POST", draft, () => {
        setPendingDelete(null);
        setEditing((current) => current?.meter_id === formMeter.id ? null : current);
        setReadingVersions((old) => ({ ...old, [formMeter.id]: (old[formMeter.id] || 0) + 1 }));
      });
  }

  function editReading(entry) {
    setEditing({ ...entry.reading, meter_id: entry.meter.id });
    setPendingDelete(null);
    formRefs.current[entry.meter.id]?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function deleteReading() {
    if (!pendingDelete) return;
    const entry = pendingDelete;
    mutate(`/api/utility/meters/${entry.meter.id}/readings/${entry.reading.id}`, "DELETE", null, () => {
      setPendingDelete(null);
      setEditing((current) => current?.meter_id === entry.meter.id && current?.id === entry.reading.id ? null : current);
    });
  }

  function meterKpis(meter) {
    const report = meter.report;
    return <>
        <Card className={meter.kind === "gas" ? "utility-gas-stat" : ""} title={meter.dual_register ? "1.8.0 – Vételezett energia" : meter.register.toLocaleLowerCase("hu").includes("visszat") ? "Visszatáplált energia" : "Időszaki fogyasztás"} value={report.value == null ? "Nincs adat" : `${report.estimated ? "≈ " : ""}${quantity(report.value, meter.unit)}`} meta={report.estimated ? "Időarányosan becsült időszaki érték" : "Leolvasások különbségéből"} icon={meter.kind === "gas" ? Flame : Zap} />
        {meter.dual_register && <Card className={meter.kind === "gas" ? "utility-gas-stat" : ""} title="2.8.0 – Visszatáplált energia" value={meter.export_report.value == null ? "Nincs adat" : `${meter.export_report.estimated ? "≈ " : ""}${quantity(meter.export_report.value, "kWh")}`} meta={meter.export_report.estimated ? "Időarányosan becsült időszaki érték" : "Leolvasások különbségéből"} icon={Zap} />}
        <Card className={meter.kind === "gas" ? "utility-gas-stat" : ""} title={meter.dual_register ? "1.8.0 – Napi átlag" : "Napi átlag"} value={quantity(report.daily_average, `${meter.unit}/nap`)} meta="A leolvasásokkal lefedett napokra" icon={Gauge} />
        <Card className={meter.kind === "gas" ? "utility-gas-stat" : ""} title="Mért lefedettség" value={`${report.covered_days} nap`} meta={`${report.missing_days} eltelt nap nincs lefedve leolvasásokkal`} icon={CalendarDays} />
    </>;
  }

  function meterSection(kind) {
    const kindMeters = meters.filter((item) => item.kind === kind);
    const meter = kindMeters.find((item) => item.id === selectedIds[kind]) || kindMeters[0];
    const report = meter?.report;
    const embedded = kind === "gas";
    const controls = meter ? <>
        <div className="utility-form-grid">
          <label>Időszak<select value={period} disabled={busy || loading} onChange={(e) => setPeriod(e.target.value)}><option value="month">Havi</option><option value="year">Naptári éves</option><option value="billing">Elszámolási éves</option><option value="all">Teljes rögzített időszak</option></select></label>
          {period !== "all" && <label>Az időszakba eső dátum<input type="date" required min="1901-01-01" max="9998-12-31" value={anchor} disabled={busy || loading} onChange={(e) => { if (/^\d{4}-\d{2}-\d{2}$/.test(e.target.value)) setAnchor(e.target.value); }} /></label>}
        </div>
        <p className="utility-help">{report.start} → {report.end} · Elszámolási év kezdete: {meter.billing_month}. hó {meter.billing_day}. nap · {meter.reminder_enabled ? `Következő / esedékes leolvasás: ${meter.reminder.next_on}` : "Emlékeztető kikapcsolva"}</p>
    </> : null;
    const content = meter ? <>
      {embedded && <>
        <div className="utility-actions">
          <IconButton type="button" icon={Pencil} disabled={busy || loading} onClick={() => setMeterEditor(meter)}>Mérő beállításai</IconButton>
        </div>
        {meterEditor?.kind === "gas" && meterEditorForm(true)}
        <details className="utility-gas-options"><summary>Időszak és mérőadatok</summary>
          <div className="utility-gas-controls">{controls}</div>
        </details>
      </>}
      {!embedded && <section className="panel utility-controls">
        <div className="panel-head"><h2>{meter.name}{meter.serial ? ` · ${meter.serial}` : ""}</h2><IconButton type="button" icon={Pencil} disabled={busy || loading} onClick={() => setMeterEditor(meter)}>Mérő beállításai</IconButton></div>
        {controls}
      </section>}
      {kind !== "gas" && <section className="utility-kpis">{meterKpis(meter)}</section>}
      <ReadingForms meters={kindMeters} embedded={embedded} today={today} editing={editing} versions={readingVersions} busy={busy || loading}
        formRefs={formRefs} onCancel={() => setEditing(null)} onSave={saveReading} />
      <ReadingHistory meters={kindMeters} embedded={embedded} visibleKinds={historyKinds} busy={busy || loading}
        onToggle={(kind, checked) => setHistoryKinds((old) => ({ ...old, [kind]: checked }))}
        onEdit={editReading} onDelete={setPendingDelete} pendingDelete={pendingDelete?.meter.kind === kind ? pendingDelete : null}
        onConfirmDelete={deleteReading} onCancelDelete={() => setPendingDelete(null)} />
      {meter.kind === "electricity" && <div className="utility-electricity-charts">
        <ConsumptionChart title={meter.dual_register ? "Havi vételezés · 1.8.0" : "Havi fogyasztás"}
          summary={`${report.estimated ? "≈ " : ""}${quantity(report.value, meter.unit)}`} rows={report.monthly} unit={meter.unit} />
        {meter.dual_register && <ConsumptionChart title="Havi visszatáplálás · 2.8.0"
          summary={`${meter.export_report.estimated ? "≈ " : ""}${quantity(meter.export_report.value, "kWh")}`} rows={meter.export_report.monthly} unit="kWh" />}
        <p className="utility-help utility-wide">Az oszlopok havi értékeket mutatnak, baloldalt a legfrissebb hónappal. Rámutatva vagy koppintva megjelenik az érték és a lefedett napok száma; a ≈ jel becsült havi bontást jelez. A hiányzó adat és a mért nulla megkülönböztethető.</p>
      </div>}
    </> : null;
    return embedded && meter ? <details className="panel utility-gas-readings" aria-labelledby="utility-gas-readings-title">
      <summary className="panel-head utility-manual-summary">
        <h2 id="utility-gas-readings-title">{meter.name} · rögzítés és előzmények</h2>
        <ChevronDown className="utility-manual-chevron" size={20} aria-hidden="true" />
      </summary>
      <div className="utility-manual-content">{content}</div>
    </details> : content;
  }

  function meterTiles(items) {
    return items.map((item) => {
        const latest = item.readings.at(-1);
        const meter = meters.find((entry) => entry.kind === item.kind && entry.id === selectedIds[item.kind]) || meters.find((entry) => entry.kind === item.kind);
        if (item.kind === "gas") return <Card key={item.id} title={item.name} icon={Flame} className="utility-meter-card"
          value={quantity(latest?.value, item.unit)} tone={item.reminder.due ? "warn" : ""}
          meta={<>{latest ? <>Utolsó leolvasás · <time dateTime={latest.read_on}>{latest.read_on}</time></> : "Még nincs leolvasás"}
            {item.reminder.due && <span className="utility-due">Leolvasás esedékes</span>}</>}>
          <strong>{quantity(latest?.value, item.unit)}</strong>
          <button type="button" className="utility-meter-select" disabled={busy || loading}
            aria-label={item.name} aria-pressed={item.id === meter?.id} onClick={() => selectMeter(item.id)} />
        </Card>;
        return <button type="button" key={item.id} disabled={busy || loading} className={`card utility-meter ${item.id === meter?.id ? "selected" : ""}`} aria-pressed={item.id === meter?.id} onClick={() => selectMeter(item.id)}>
          <span className="card-title">{item.kind === "gas" ? <Flame size={16} aria-hidden="true" /> : <Zap size={16} aria-hidden="true" />}<span>{item.name}</span></span>
          <span className="utility-meter-readings">
            <span><small>{item.dual_register ? "1.8.0 · Vételezés" : item.register || "Óraállás"}</small><strong>{quantity(latest?.value, item.unit)}</strong></span>
            {item.dual_register && <span><small>2.8.0 · Visszatáplálás</small><strong>{quantity(latest?.export_value, item.unit)}</strong></span>}
          </span>
          <span className="utility-meter-meta">{latest ? <>Utolsó leolvasás · <time dateTime={latest.read_on}>{latest.read_on}</time></> : "Még nincs leolvasás"}</span>
          {item.reminder.due && <span className="utility-due">Leolvasás esedékes</span>}
        </button>;
    });
  }

  function meterEditorForm(embedded = false) {
    return meterEditor ? <MeterForm embedded={embedded} key={meterEditor === "new" ? "new" : `meter-${meterEditor.id}`} meter={meterEditor === "new" ? null : meterEditor} busy={busy || loading}
      onCancel={() => setMeterEditor(null)} onSave={(draft) => mutate(`/api/utility/meters${meterEditor === "new" ? "" : `/${meterEditor.id}`}`, meterEditor === "new" ? "POST" : "PUT", draft,
        (result) => { setSelectedIds((old) => ({ ...old, [draft.kind]: result.id })); setMeterEditor(null); })} /> : null;
  }

  return <section className="utility-page v2-page">
    <section className="stats-head v2-toolbar">
      <div><h2><Gauge size={22} aria-hidden="true" /> Utility</h2><p>P1-mérési adatok, villany- és gázóraállások, fogyasztások és leolvasási emlékeztetők</p></div>
      <div className="utility-actions"><IconButton type="button" icon={Plus} disabled={busy || loading} onClick={() => { setMeterEditor("new"); setEditing(null); }}>Új mérő / regiszter</IconButton><IconButton type="button" icon={RefreshCw} disabled={loading || busy} onClick={() => setRevision((old) => old + 1)}>Frissítés</IconButton></div>
    </section>
    {error && <div className="error-box" role="alert">{error}</div>}
    {loading && <p role="status">Adatok betöltése…</p>}
    <UtilityP1 meterTiles={<>
      <GrowattProductionTile />
      {meterTiles(gasMeters)}
      {gasMeter && meterKpis(gasMeter)}
    </>}>
      <EnergyHistory />
      {gasMeters.map((item) => <GasConsumptionChart key={item.id} meter={item} />)}
    </UtilityP1>
    <EnergyCost />
    <EnergyWorkbench />
    {meterEditor === "new" && meterEditorForm()}
    {meterSection("gas")}
    {meters.some((item) => item.kind === "electricity") && <details className="panel utility-electricity-manual" aria-labelledby="utility-electricity-manual-title">
      <summary className="panel-head utility-manual-summary">
        <h2 id="utility-electricity-manual-title"><Zap size={18} aria-hidden="true" /> Kézi villanyóra-rögzítés</h2>
        <ChevronDown className="utility-manual-chevron" size={20} aria-hidden="true" />
      </summary>
      <div className="utility-manual-content">
        <div className="utility-manual-meters">{meterTiles(meters.filter((item) => item.kind === "electricity"))}</div>
        {meterEditor?.kind === "electricity" && meterEditorForm()}
        {meterSection("electricity")}
      </div>
    </details>}
  </section>;
}
