import { useCallback, useEffect, useRef, useState } from "react";

export function useAuditLog({
  sessionId,
  dataContext = "SCENARIO_REPLAY",
  scenarioId = null,
  generation = null,
  apiClient,
}) {
  const [auditData, setAuditData] = useState(null);
  const [actionFilter, setActionFilter] = useState("");
  const [limit, setLimit] = useState(20);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const reqSeqRef = useRef(0);

  useEffect(() => {
    setActionFilter("");
    setOffset(0);
    setAuditData(null);
  }, [sessionId, dataContext, scenarioId, generation]);

  const fetchAudit = useCallback(async () => {
    if (!apiClient) {
      setAuditData(null);
      return null;
    }
    const reqId = ++reqSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.getAudit({
        verify_chain: true,
        action: actionFilter || undefined,
        data_context: dataContext || undefined,
        scenario_id: scenarioId || undefined,
        limit,
        offset,
      });
      if (reqId !== reqSeqRef.current) return null;
      setAuditData(res);
      return res;
    } catch (err) {
      if (reqId !== reqSeqRef.current) return null;
      setError({
        code: err?.code || "AUDIT_ERROR",
        message: err?.message || "Unable to load audit history.",
        retryable: err?.retryable ?? true,
      });
      return null;
    } finally {
      if (reqId === reqSeqRef.current) setLoading(false);
    }
  }, [apiClient, actionFilter, dataContext, scenarioId, limit, offset]);

  useEffect(() => {
    fetchAudit();
  }, [fetchAudit]);

  return {
    auditData,
    actionFilter,
    setActionFilter: (val) => {
      setOffset(0);
      setActionFilter(val);
    },
    limit,
    setLimit: (val) => {
      setOffset(0);
      setLimit(val);
    },
    offset,
    setOffset,
    loading,
    error,
    refreshAudit: fetchAudit,
  };
}
