import { usePolledContext } from "./apiClient";

export const OPENING_SENSORS_PATH = "/api/context/opening_sensors";
export const OPENING_SENSORS_REFRESH_MS = 5000;

export function useOpeningSensors(fallback = []) {
  const { data, error, refresh } = usePolledContext(OPENING_SENSORS_PATH, {
    intervalMs: OPENING_SENSORS_REFRESH_MS,
  });
  // A successful empty list must also replace the older statistics snapshot.
  return { sensors: data?.opening_sensors ?? fallback, error, refresh };
}
