import React, { useRef, useState } from "react";
import { Brush, Filter, Package, ScanLine } from "lucide-react";
import { dateText } from "../../formatters";

const entries = [
  { key: "filter", label: "Szűrő", icon: Filter },
  { key: "side_brush", label: "Oldalkefe", icon: Brush },
  { key: "main_brush", label: "Főkefe", icon: Brush },
  { key: "sensors", label: "Szenzorok", icon: ScanLine, cleaning: true },
];

function counter(value, maximum) {
  return Number.isInteger(value) && value >= 0 && value <= maximum ? value : null;
}

export default function X10Consumables({ data, nowMs = Date.now(), busy = false, online = false, onAcknowledge }) {
  const [confirmKey, setConfirmKey] = useState(null);
  const [pendingKey, setPendingKey] = useState(null);
  const [error, setError] = useState("");
  const submitting = useRef(false);
  const sampledAt = Number(data?.sampled_at) || 0;
  const outdated = sampledAt > 0 && nowMs / 1000 - sampledAt > 1800;
  async function acknowledge(key) {
    if (submitting.current) return;
    submitting.current = true;
    setPendingKey(key);
    setError("");
    try {
      await onAcknowledge(key);
    } catch {
      setError("A nyugtázást nem sikerült visszaigazolni. Ellenőrizd az appban az aktuális értéket.");
    } finally {
      submitting.current = false;
      setPendingKey(null);
      setConfirmKey(null);
    }
  }
  return (
    <article className="panel x10-consumables-panel">
      <div className="panel-head">
        <h2>Karbantartás</h2>
        <span>{sampledAt ? `Frissítve: ${dateText(sampledAt * 1000)}` : "Adatokra vár"}</span>
      </div>
      {(data?.error || outdated) && (
        <p className="x10-consumables-note" role="status">
          {data?.error === "partial_response" ? "Néhány adat nem érhető el."
            : sampledAt ? "Az utolsó sikeres lekérdezés adatai láthatók."
              : "Az adatok most nem érhetők el."}
        </p>
      )}
      {error && <p className="x10-consumables-note" role="status">{error}</p>}
      <div className="x10-consumables-grid">
        {entries.map(({ key, label, icon: Icon, cleaning }) => {
          const item = data?.items?.[key];
          const percent = counter(item?.percent, 100);
          const hours = counter(item?.hours, 65535);
          const due = percent === 0 || hours === 0;
          const canAcknowledge = online && !busy && pendingKey === null && sampledAt > 0
            && !outdated && !data?.error && percent !== null && percent < 100 && typeof onAcknowledge === "function";
          return (
            <div key={key} className={`x10-consumable${due ? " is-due" : percent !== null && percent <= 20 ? " is-low" : ""}`}>
              <div className="x10-consumable-title">
                <Icon size={17} aria-hidden="true" />
                <span>{label}</span>
                <strong>{percent === null ? "Nincs adat" : `${percent}%`}</strong>
              </div>
              {percent !== null && (
                <div className="x10-consumable-meter" role="meter" aria-label={`${label} hátralévő élettartama`}
                  aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
                  <span style={{ width: `${percent}%` }} />
                </div>
              )}
              <span className="x10-consumable-time">{hours === null ? "Üzemidő nem érhető el" : `${hours} óra van hátra`}</span>
              {due && <span className="x10-consumable-due">{cleaning ? "Tisztítás esedékes" : "Csere esedékes"}</span>}
              {confirmKey === key ? (
                <div className="x10-consumable-confirm" role="group" aria-label={`${label} nyugtázásának megerősítése`}>
                  <p>{cleaning ? "Megtisztítottad a szenzorokat?" : "Kicserélted ezt az alkatrészt?"} A számláló 100%-ról újraindul.</p>
                  <div>
                    <button type="button" disabled={!canAcknowledge} onClick={() => acknowledge(key)}>
                      {pendingKey === key ? "Visszaigazolásra vár…" : "Igen, nyugtázom"}
                    </button>
                    <button type="button" className="secondary" disabled={pendingKey !== null} onClick={() => setConfirmKey(null)}>Mégse</button>
                  </div>
                </div>
              ) : (
                <button type="button" className="secondary x10-consumable-ack" disabled={!canAcknowledge}
                  aria-label={`${label}: ${cleaning ? "tisztítás" : "csere"} nyugtázása`}
                  title={percent === 100 ? "A számláló már 100%-on áll." : !online ? "A robot nem elérhető." : undefined}
                  onClick={() => { setError(""); setConfirmKey(key); }}>
                  {percent === 100 ? "Számláló 100%-on" : cleaning ? "Tisztítás nyugtázása" : "Csere nyugtázása"}
                </button>
              )}
            </div>
          );
        })}
      </div>
      <div className="x10-consumable-bag">
        <Package size={17} aria-hidden="true" />
        <strong>Porzsák</strong>
        <span>Szükség szerint cserélendő</span>
      </div>
    </article>
  );
}
