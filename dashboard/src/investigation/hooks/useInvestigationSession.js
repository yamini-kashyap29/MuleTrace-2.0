import { useCallback, useState } from "react";
import { mergeDeduplicatedEvents } from "../utils/formatters";

/**
 * Shared investigation session hook.
 * Consumes Yamini's demoApi client (or an injected test double) and
 * deduplicates events by (session_id, seq).
 */
export function useInvestigationSession({ sessionId, apiClient }) {
  const [events, setEvents] = useState([]);
  const [cursor, setCursor] = useState(0);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  const gatewayAvailable = Boolean(apiClient);

  const pollEvents = useCallback(async () => {
    if (!apiClient || !sessionId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.getEvents({ sessionId, after: cursor });
      const incoming = Array.isArray(res?.events)
        ? res.events
        : Array.isArray(res?.items)
          ? res.items
          : [];
      if (incoming.length > 0) {
        setEvents((prev) => mergeDeduplicatedEvents(prev, incoming));
        const maxSeq = Math.max(...incoming.map((e) => e.seq ?? 0));
        if (maxSeq > cursor) setCursor(maxSeq);
      }
    } catch (err) {
      setError({
        message: err?.message || "Unable to reach demo gateway.",
        retryable: err?.retryable ?? true,
      });
    } finally {
      setLoading(false);
    }
  }, [apiClient, sessionId, cursor]);

  return {
    gatewayAvailable,
    events,
    cursor,
    loading,
    error,
    pollEvents,
  };
}
