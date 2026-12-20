import { useEffect, useState } from "react";
import { Bell } from "lucide-react";
import { api } from "../../apiClient";

export default function UtilityReminders({ onOpen }) {
  const [due, setDue] = useState([]);
  useEffect(() => {
    let active = true;
    let pending = false;
    async function load() {
      if (pending) return;
      pending = true;
      try {
        const data = await api("/api/utility/reminders");
        if (active) setDue(data.due || []);
      } catch { /* The utility page reports API errors; the home view stays available. */ }
      finally { pending = false; }
    }
    function refresh() { if (document.visibilityState === "visible") load(); }
    load();
    const timer = window.setInterval(refresh, 60000);
    window.addEventListener("hc-utility-change", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener("hc-utility-change", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);
  if (!due.length) return null;
  return <aside className="utility-reminder" aria-label="Óraleolvasási emlékeztető">
    <Bell size={20} aria-hidden="true" />
    <div><strong>Esedékes az óraállás rögzítése</strong><span>{due.map((m) => m.name).join(" · ")}</span></div>
    <button type="button" onClick={onOpen}>Óraállás rögzítése</button>
  </aside>;
}
