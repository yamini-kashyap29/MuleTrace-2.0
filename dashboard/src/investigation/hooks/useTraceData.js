import { useCallback, useEffect, useRef, useState } from "react";

export const SEED_PENDING_MESSAGE =
  "Tracing will be available once the first transfer has settled.";

export function hasSettledSeed(status) {
  if (!status?.seed_txn_id || !Array.isArray(status?.events_processed)) {
    return false;
  }
  const seed = status.events_processed.find(
    (ev) => ev?.txn_id === status.seed_txn_id
  );
  if (!seed) return false;
  const s = String(seed.status || "").toUpperCase();
  return s === "SETTLED" || s === "COMPLETED";
}

/**
 * Automatically fetches backend-derived trace after each confirmed scenario step
 * when a settled seed exists. Discards stale responses on scenario/generation change.
 */
export function useTraceData({ scenarioId, sessionId, status, apiClient, refreshKey = null }) {
  const [traceData, setTraceData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const reqSeqRef = useRef(0);
  const abortRef = useRef(null);

  const settled = hasSettledSeed(status);
  const generation = status?.generation ?? null;
  const currentStep = status?.current_step ?? 0;

  const fetchTrace = useCallback(async () => {
    if (!apiClient || !scenarioId || !settled) {
      setTraceData(null);
      setError(null);
      return null;
    }
    if (abortRef.current) abortRef.current.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const reqId = ++reqSeqRef.current;

    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.getScenarioTrace(scenarioId, {
        generation,
        signal: controller.signal,
      });
      if (reqId !== reqSeqRef.current) return null;
      if (res?.generation != null && generation != null && res.generation !== generation) {
        return null;
      }
      setTraceData(res);
      return res;
    } catch (err) {
      if (err?.name === "AbortError" || reqId !== reqSeqRef.current) return null;
      setError({
        code: err?.code || "TRACE_ERROR",
        message: err?.message || "Unable to load trace data.",
        retryable: err?.retryable ?? true,
      });
      return null;
    } finally {
      if (reqId === reqSeqRef.current) setLoading(false);
    }
  }, [apiClient, scenarioId, settled, generation]);

  useEffect(() => {
    fetchTrace();
    return () => {
      if (abortRef.current) abortRef.current.abort();
    };
  }, [scenarioId, sessionId, generation, currentStep, settled, refreshKey, fetchTrace]);

  return {
    traceData,
    loading,
    error,
    settled,
    unavailableReason: !settled ? SEED_PENDING_MESSAGE : null,
    refreshTrace: fetchTrace,
  };
}
