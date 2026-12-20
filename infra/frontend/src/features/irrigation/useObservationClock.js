import { useEffect, useState } from "react";
import { observationTime } from "../../observationClock.mjs";

export default function useObservationClock(section) {
  const [tick, setTick] = useState(() => performance.now());
  useEffect(() => {
    const update = () => setTick(performance.now());
    const timer = window.setInterval(update, 1000);
    document.addEventListener("visibilitychange", update);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", update);
    };
  }, []);
  // A response can arrive between ticks: never evaluate it using the old tick.
  return observationTime(section, Math.max(tick, performance.now()));
}
