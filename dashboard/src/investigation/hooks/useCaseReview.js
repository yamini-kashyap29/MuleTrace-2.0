import { useCallback, useEffect, useRef, useState } from "react";
import { generateOperationId } from "./useScenarioReplay";
import { mapCaseResponse } from "../utils/caseHelpers";

/**
 * Manages C3 case evaluation, case reads, and analyst recommendation approval.
 * Invalidation: clears displayed case when scenarioId, sessionId, or generation changes.
 */
export function useCaseReview({ scenarioId, sessionId, generation, apiClient }) {
  const [caseData, setCaseData] = useState(null);
  const [ledgerResult, setLedgerResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [mutating, setMutating] = useState(false);
  const [error, setError] = useState(null);
  const [pendingEvalOpId, setPendingEvalOpId] = useState(null);
  const inFlightRef = useRef(false);

  useEffect(() => {
    setCaseData(null);
    setLedgerResult(null);
    setError(null);
    setPendingEvalOpId(null);
  }, [scenarioId, sessionId, generation]);

  const evaluateCase = useCallback(async () => {
    if (!apiClient || !scenarioId || inFlightRef.current) return null;
    inFlightRef.current = true;
    setMutating(true);
    setError(null);
    const opId = pendingEvalOpId || generateOperationId();
    try {
      const res = await apiClient.evaluateScenario(scenarioId, {
        operation_id: opId,
        generation,
      });
      setPendingEvalOpId(null);
      setCaseData(mapCaseResponse({ ...res, scenario_id: scenarioId }, { scenario_id: scenarioId }));
      return res;
    } catch (err) {
      if (err?.code === "TIMEOUT" || err?.status === 408 || err?.status === 504) {
        setPendingEvalOpId(opId);
      }
      setError({
        code: err?.code || "EVALUATE_FAILED",
        message: err?.message || "Unable to evaluate scenario case.",
        retryable: err?.retryable ?? true,
      });
      return null;
    } finally {
      inFlightRef.current = false;
      setMutating(false);
    }
  }, [apiClient, scenarioId, generation, pendingEvalOpId]);

  const refreshCase = useCallback(
    async (caseId) => {
      if (!apiClient || !caseId) return null;
      if (typeof apiClient.getCase !== "function") {
        setError({
          code: "CASE_READ_UNAVAILABLE",
          message: "The shared demo gateway does not publish a supported case-read route.",
          retryable: false,
        });
        return null;
      }
      setLoading(true);
      setError(null);
      try {
        const res = await apiClient.getCase(caseId, {
          data_context: "SCENARIO_REPLAY",
          scenario_id: scenarioId,
        });
        setCaseData((current) =>
          mapCaseResponse({ ...res, scenario_id: scenarioId }, current ?? { scenario_id: scenarioId })
        );
        return res;
      } catch (err) {
        setError({
          code: err?.code || "CASE_READ_FAILED",
          message: err?.message || "Unable to read current case.",
          retryable: err?.retryable ?? true,
        });
        return null;
      } finally {
        setLoading(false);
      }
    },
    [apiClient, scenarioId]
  );

  const submitDecision = useCallback(
    async ({ caseId, decision, reasonCode, expectedVersion }) => {
      if (!apiClient || !caseId || inFlightRef.current) return null;
      inFlightRef.current = true;
      setMutating(true);
      setError(null);
      const opId = generateOperationId();
      try {
        const res = await apiClient.decideCase(caseId, {
          decision,
          expected_version: expectedVersion,
          operation_id: opId,
          reason_code: reasonCode,
          data_context: "SCENARIO_REPLAY",
          scenario_id: scenarioId,
        });
        setCaseData((current) =>
          mapCaseResponse({ ...res, scenario_id: scenarioId }, current ?? { scenario_id: scenarioId })
        );
        return res;
      } catch (err) {
        if (err?.status === 409) {
          await refreshCase(caseId);
        }
        setError({
          code: err?.code || "DECISION_FAILED",
          message: err?.message || "Unable to submit case decision.",
          retryable: err?.retryable ?? false,
        });
        return null;
      } finally {
        inFlightRef.current = false;
        setMutating(false);
      }
    },
    [apiClient, scenarioId, refreshCase]
  );

  const holdTransaction = useCallback(
    async ({ txnId, caseId, expectedVersion, reasonCode, ttlSec = 3600 }) => {
      if (!apiClient || !txnId || !caseId || inFlightRef.current) return null;
      inFlightRef.current = true;
      setMutating(true);
      setError(null);
      const opId = generateOperationId();
      try {
        const res = await apiClient.holdTransaction(caseId, {
          txn_id: txnId,
          case_id: caseId,
          expected_version: expectedVersion,
          operation_id: opId,
          reason_code: reasonCode,
          ttl_sec: ttlSec,
          data_context: "SCENARIO_REPLAY",
          scenario_id: scenarioId,
          synthetic_confirmation: true,
        });
        if (res?.case) {
          setCaseData((current) =>
            mapCaseResponse({ ...res, scenario_id: scenarioId }, current ?? { scenario_id: scenarioId })
          );
        }
        if (res?.ledger_result) setLedgerResult(res.ledger_result);
        return res;
      } catch (err) {
        if (err?.status === 409) await refreshCase(caseId);
        setError({
          code: err?.code || "HOLD_FAILED",
          message: err?.message || "Unable to place transaction hold.",
          retryable: err?.retryable ?? false,
        });
        return null;
      } finally {
        inFlightRef.current = false;
        setMutating(false);
      }
    },
    [apiClient, scenarioId, refreshCase]
  );

  const releaseTransaction = useCallback(
    async ({ txnId, caseId, expectedVersion, reasonCode }) => {
      if (!apiClient || !txnId || !caseId || inFlightRef.current) return null;
      inFlightRef.current = true;
      setMutating(true);
      setError(null);
      const opId = generateOperationId();
      try {
        const res = await apiClient.releaseTransaction(caseId, {
          txn_id: txnId,
          case_id: caseId,
          expected_version: expectedVersion,
          operation_id: opId,
          reason_code: reasonCode,
          data_context: "SCENARIO_REPLAY",
          scenario_id: scenarioId,
          synthetic_confirmation: true,
        });
        if (res?.case) {
          setCaseData((current) =>
            mapCaseResponse({ ...res, scenario_id: scenarioId }, current ?? { scenario_id: scenarioId })
          );
        }
        if (res?.ledger_result) setLedgerResult(res.ledger_result);
        return res;
      } catch (err) {
        if (err?.status === 409) await refreshCase(caseId);
        setError({
          code: err?.code || "RELEASE_FAILED",
          message: err?.message || "Unable to release transaction.",
          retryable: err?.retryable ?? false,
        });
        return null;
      } finally {
        inFlightRef.current = false;
        setMutating(false);
      }
    },
    [apiClient, scenarioId, refreshCase]
  );

  return {
    caseData,
    ledgerResult,
    loading,
    mutating,
    error,
    pendingEvalOpId,
    evaluateCase,
    refreshCase,
    submitDecision,
    holdTransaction,
    releaseTransaction,
  };
}
