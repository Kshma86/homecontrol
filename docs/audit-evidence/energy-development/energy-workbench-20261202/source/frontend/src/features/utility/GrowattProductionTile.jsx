import { Sun } from "lucide-react";
import { usePolledContext } from "../../apiClient";
import { Card } from "../../uiPrimitives";
import { quantity } from "./utilityModel.mjs";

function reading(state, key) {
  const value = state?.[key]?.value;
  return (typeof value === "number" || typeof value === "string" && value.trim() !== "")
    && Number.isFinite(Number(value)) && Number(value) >= 0 ? Number(value) : null;
}

export function GrowattProductionContent({ data, loading = false, error = "" }) {
  const state = data?.state;
  const power = reading(state, "plant_output_power_w") ?? reading(state, "output_power_w");
  const today = reading(state, "plant_energy_today_kwh") ?? reading(state, "energy_today_kwh");
  const offline = Boolean(error) || ["offline", "unavailable"].includes(data?.summary?.status || data?.entity?.status);
  const value = power === null ? loading ? "Betöltés…" : "Nincs adat"
    : power >= 1000 ? quantity(power / 1000, "kW") : quantity(power, "W");
  return <Card title="Growatt termelés" icon={Sun} value={value} className="utility-growatt"
    tone={offline ? "warn" : ""} meta={<>
      <span>Mai termelés: {quantity(today, "kWh")}</span>
      {offline && <span className="utility-cell-note">Nem friss adat</span>}
    </>} />;
}

export default function GrowattProductionTile() {
  const { data, loading, error } = usePolledContext("/api/context/solar", { intervalMs: 30000 });
  return <GrowattProductionContent data={data} loading={loading} error={error} />;
}
