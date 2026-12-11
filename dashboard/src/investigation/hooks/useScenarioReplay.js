import { useCallback, useEffect, useRef, useState } from "react";

export function generateOperationId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

/**
 * Authoritative scenario replay controller for C1 Part A.
 * - Never increments cursor before backend confirmation.
 * - Uses strict UUID operation_id per mutation, preserved on uncertain retry.
 * - Discards stale read responses when scenario, session, or generation changes.
 */
export function useScenarioReplay({ scenarioId, sessionId, apiClient }) {
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(false);
  const [mutating, setMutating] = useState(false);
  const [runningToEnd, setRunningToEnd] = useState(false);
  const [error, setError] = useState(null);
  const [pendingRetryOp, setPendingRetryOp] = useState(null);

  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);
  const pauseRequestedRef = useRef(false);
  const inFlightRef = useRef(false);

  const refreshStatus = useCallback(async () => {
    if (!apiClient || !scenarioId) return null;
    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;
    const reqId = ++requestSeqRef.current;

    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.getScenarioStatus(scenarioId, {
        signal: controller.signal,
      });
      if (reqId !== requestSeqRef.current) return null;
      setStatus(data);
      return data;
    } catch (err) {
      if (err?.name === "AbortError" || reqId !== requestSeqRef.current) {
        return null;
      }
      setError({
        code: err?.code || "STATUS_ERROR",
        message: err?.message || "Unable to load scenario status.",
        retryable: err?.retryable ?? true,
      });
      return null;
    } finally {
      if (reqId === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [apiClient, scenarioId]);

  useEffect(() => {
    setStatus(null);
    setError(null);
    setPendingRetryOp(null);
    pauseRequestedRef.current = true;
    setRunningToEnd(false);
    refreshStatus();
    return () => {
      if (abortRef.current) abortRef.current.abort();
    };
  }, [scenarioId, sessionId, refreshStatus]);

  const executeStep = useCallback(
    async (reuseOp = null) => {
      if (!apiClient || !status || inFlightRef.current) return null;
      inFlightRef.current = true;
      setMutating(true);
      setError(null);

      const opId = reuseOp?.operation_id || generateOperationId();
      const expectedGen = reuseOp?.expected_generation ?? status.generation;
      const expectedStep = reuseOp?.expected_step ?? status.current_step;

      try {
        const updated = await apiClient.stepScenario(scenarioId, {
          operation_id: opId,
          expected_generation: expectedGen,
          expected_step: expectedStep,
          mode: "step",
          max_events: 1,
        });
        setPendingRetryOp(null);
        setStatus(updated);
        return updated;
      } catch (err) {
        if (err?.status === 409 || err?.code === "STALE_GENERATION") {
          setPendingRetryOp(null);
          await refreshStatus();
          setError({
            code: "CONFLICT",
            message: "Scenario state changed on the server. Status has been refreshed.",
            retryable: false,
          });
        } else if (err?.code === "TIMEOUT" || err?.status === 408 || err?.status === 504) {
          setPendingRetryOp({
            kind: "step",
            operation_id: opId,
            expected_generation: expectedGen,
            expected_step: expectedStep,
          });
          await refreshStatus();
          setError({
            code: "TIMEOUT",
            message: "Step request timed out. Status reconciled; you may safely retry with the same operation ID.",
            retryable: true,
          });
        } else {
          setError({
            code: err?.code || "STEP_FAILED",
            message: err?.message || "Failed to advance scenario step.",
            retryable: err?.retryable ?? true,
          });
        }
        return null;
      } finally {
        inFlightRef.current = false;
        setMutating(false);
      }
    },
    [apiClient, scenarioId, status, refreshStatus]
  );

  const runToEnd = useCallback(async () => {
    if (!apiClient || !status || inFlightRef.current) return;
    pauseRequestedRef.current = false;
    setRunningToEnd(true);

    let current = status;
    const maxSteps = Math.max(0, Number(current.remaining_events ?? 0));
    for (let i = 0; i < maxSteps; i += 1) {
      if (pauseRequestedRef.current) break;
      if ((current.remaining_events ?? 0) <= 0) break;

      inFlightRef.current = true;
      setMutating(true);
      const opId = generateOperationId();
      try {
        const nextStatus = await apiClient.stepScenario(scenarioId, {
          operation_id: opId,
          expected_generation: current.generation,
          expected_step: current.current_step,
          mode: "step",
          max_events: 1,
        });
        current = nextStatus;
        setStatus(nextStatus);
      } catch (err) {
        setError({
          code: err?.code || "RUN_INTERRUPTED",
          message: err?.message || "Sequential run stopped due to an error.",
          retryable: true,
        });
        await refreshStatus();
        break;
      } finally {
        inFlightRef.current = false;
        setMutating(false);
      }
    }
    setRunningToEnd(false);
  }, [apiClient, scenarioId, status, refreshStatus]);

  const pauseRun = useCallback(() => {
    pauseRequestedRef.current = true;
    setRunningToEnd(false);
  }, []);

  const resetScenario = useCallback(async () => {
    if (!apiClient || !status || inFlightRef.current) return null;
    inFlightRef.current = true;
    setMutating(true);
    setError(null);
    const opId = generateOperationId();
    try {
      const resetRes = await apiClient.resetScenario(scenarioId, {
        operation_id: opId,
        expected_generation: status.generation,
      });
      setPendingRetryOp(null);
      setStatus(resetRes);
      return resetRes;
    } catch (err) {
      if (err?.status === 409 || err?.code === "STALE_GENERATION") {
        await refreshStatus();
      }
      setError({
        code: err?.code || "RESET_FAILED",
        message: err?.message || "Failed to reset scenario.",
        retryable: err?.retryable ?? true,
      });
      return null;
    } finally {
      inFlightRef.current = false;
      setMutating(false);
    }
  }, [apiClient, scenarioId, status, refreshStatus]);

  return {
    status,
    loading,
    mutating,
    runningToEnd,
    error,
    pendingRetryOp,
    refreshStatus,
    executeStep: () => executeStep(pendingRetryOp),
    runToEnd,
    pauseRun,
    resetScenario,
  };
}
