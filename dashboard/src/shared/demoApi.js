/**
 * Shared frontend API client for the MuleTrace 2.0 demo gateway (/demo/v1).
 *
 * Used by Issue #1 (MulePay), Issue #2 (Bank command centre), and Issue #3 (Investigation).
 * Never stores core banking credentials, HMAC keys, or analyst secrets in JS.
 * All session authentication relies on same-origin HttpOnly cookies.
 */

export const DEMO_API_BASE = "/demo/v1";
export const DEFAULT_POLL_INTERVAL_MS = 1500;
const MIN_POLL_INTERVAL_MS = 1000;
const MAX_POLL_INTERVAL_MS = 2000;
const MAX_BACKOFF_MS = 12000;
const EXPIRED_ERROR_CODES = new Set([
  "ERR_SESSION_EXPIRED",
  "ERR_SESSION_TERMINATED",
  "ERR_SESSION_NOT_FOUND",
  "ERR_UNAUTHENTICATED",
]);
const RECONCILE_EVENT_TYPES = new Set([
  "PAYMENT_REQUESTED",
  "PAYMENT_ACCEPTED",
  "PAYMENT_REJECTED",
  "ASSESSMENT_AVAILABLE",
  "ASSESSMENT_UNAVAILABLE",
  "REVIEW_NOTICE",
  "BEHAVIOURAL_RULE_ALERT",
  "CUSTOMER_RESPONSE",
  "BANK_REVIEW_UPDATED",
  "LEDGER_CONFIRMED",
]);

export class DemoApiError extends Error {
  constructor({
    code = "ERR_GATEWAY",
    message = "Gateway request failed.",
    status = 0,
    retryable = false,
    retryAfterMs = 0,
  } = {}) {
    super(message);
    this.name = "DemoApiError";
    this.code = code;
    this.status = status;
    this.retryable = Boolean(retryable);
    this.retryAfterMs = Number(retryAfterMs) || 0;
  }
}

/**
 * Cryptographically random UUID v4 generator compatible with non-HTTPS
 * private-LAN HTTP contexts where crypto.randomUUID() may be unavailable.
 */
export function generateOperationId() {
  const cryptoObj = typeof globalThis !== "undefined" ? globalThis.crypto : null;
  if (cryptoObj && typeof cryptoObj.randomUUID === "function") {
    return cryptoObj.randomUUID();
  }
  if (!cryptoObj || typeof cryptoObj.getRandomValues !== "function") {
    throw new DemoApiError({
      code: "ERR_CRYPTO_UNAVAILABLE",
      message: "Secure random generator is unavailable in this browser.",
      retryable: false,
    });
  }
  const bytes = new Uint8Array(16);
  cryptoObj.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0"));
  return `${hex.slice(0, 4).join("")}-${hex.slice(4, 6).join("")}-${hex.slice(6, 8).join("")}-${hex.slice(8, 10).join("")}-${hex.slice(10, 16).join("")}`;
}

/**
 * Convert a rupee string/number (e.g. "1500" or "125.50") to exact integer paise
 * without floating-point rounding drift. Returns null if invalid.
 */
export function rupeesToPaise(input) {
  const raw = String(input ?? "").trim().replace(/,/g, "");
  if (!/^\d+(\.\d{1,2})?$/.test(raw)) {
    return null;
  }
  const [wholePart, fracPart = ""] = raw.split(".");
  const whole = Number.parseInt(wholePart, 10);
  const paisePart = Number.parseInt(fracPart.padEnd(2, "0"), 10);
  if (!Number.isSafeInteger(whole) || !Number.isSafeInteger(paisePart)) {
    return null;
  }
  const total = whole * 100 + paisePart;
  if (!Number.isSafeInteger(total) || total < 100 || total > 50_000_000) {
    return null;
  }
  return total;
}

export function formatPaiseToInr(amountPaise) {
  if (typeof amountPaise !== "number" || !Number.isFinite(amountPaise)) {
    return "₹0.00";
  }
  const rupees = amountPaise / 100;
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(rupees);
}

function buildQuery(params = {}) {
  const sp = new URLSearchParams();
  for (const [key, val] of Object.entries(params)) {
    if (val !== undefined && val !== null && val !== "") {
      sp.set(key, String(val));
    }
  }
  const str = sp.toString();
  return str ? `?${str}` : "";
}

function parseRetryAfterMs(headerVal) {
  if (!headerVal) return 0;
  const trimmed = String(headerVal).trim();
  const seconds = Number(trimmed);
  if (Number.isFinite(seconds) && seconds > 0) {
    return Math.min(MAX_BACKOFF_MS, Math.ceil(seconds * 1000));
  }
  const dateMs = Date.parse(trimmed);
  if (Number.isFinite(dateMs)) {
    return Math.min(MAX_BACKOFF_MS, Math.max(0, dateMs - Date.now()));
  }
  return 0;
}

/**
 * Merge incoming gateway events into existing list, deduplicating by (session_id, seq)
 * and returning { events, cursor }.
 */
export function mergeAndDedupeEvents(existingEvents = [], incomingEvents = []) {
  const byKey = new Map();
  let maxSeq = 0;

  for (const ev of existingEvents) {
    if (!ev || typeof ev.seq !== "number") continue;
    const key = `${ev.session_id || "none"}:${ev.seq}`;
    byKey.set(key, ev);
    if (ev.seq > maxSeq) maxSeq = ev.seq;
  }

  for (const ev of incomingEvents) {
    if (!ev || typeof ev.seq !== "number") continue;
    const key = `${ev.session_id || "none"}:${ev.seq}`;
    byKey.set(key, ev);
    if (ev.seq > maxSeq) maxSeq = ev.seq;
  }

  const events = Array.from(byKey.values()).sort((a, b) => a.seq - b.seq);
  return { events, cursor: maxSeq };
}

export function createDemoApiClient({ baseUrl = DEMO_API_BASE, actorHint = null } = {}) {
  const normalizedBase = baseUrl.replace(/\/+$/, "");

  async function request(path, { method = "GET", body, signal, actor = actorHint } = {}) {
    const headers = {
      "X-Requested-With": "MuleTraceDemo",
    };
    if (actor) {
      headers["X-Demo-Actor"] = actor;
    }

    const options = {
      method,
      headers,
      credentials: "same-origin",
      signal,
    };

    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }

    let response;
    try {
      response = await fetch(`${normalizedBase}${path}`, options);
    } catch (err) {
      if (err && err.name === "AbortError") {
        throw err;
      }
      throw new DemoApiError({
        code: "ERR_NETWORK",
        message: "Unable to reach the demo gateway.",
        status: 0,
        retryable: true,
      });
    }

    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("json")
      ? await response.json().catch(() => null)
      : null;

    if (!response.ok) {
      const retryAfterMs = parseRetryAfterMs(response.headers.get("retry-after"));
      throw new DemoApiError({
        code: (payload && payload.code) || `ERR_HTTP_${response.status}`,
        message: (payload && payload.message) || `Gateway request failed (${response.status}).`,
        status: response.status,
        retryable:
          Boolean(payload && payload.retryable) ||
          response.status >= 500 ||
          response.status === 429,
        retryAfterMs,
      });
    }

    return payload;
  }

  return {
    operatorLogin: (operatorToken, options = {}) =>
      request("/operator/login", {
        method: "POST",
        body: { operator_token: operatorToken },
        actor: "operator",
        ...options,
      }),

    operatorLogout: (options = {}) =>
      request("/operator/logout", {
        method: "POST",
        body: {},
        actor: "operator",
        ...options,
      }),

    createSession: ({ personaId = "payer_hdfc_01", ttlSeconds, pairTtlSeconds } = {}, options = {}) =>
      request("/sessions", {
        method: "POST",
        body: {
          persona_id: personaId,
          ...(ttlSeconds !== undefined ? { ttl_seconds: ttlSeconds } : {}),
          ...(pairTtlSeconds !== undefined ? { pair_ttl_seconds: pairTtlSeconds } : {}),
        },
        actor: "operator",
        ...options,
      }),

    resetSession: (sessionId = null, options = {}) =>
      request("/sessions/reset", {
        method: "POST",
        body: sessionId ? { session_id: sessionId } : {},
        actor: "operator",
        ...options,
      }),

    pair: (code, options = {}) =>
      request("/pair", {
        method: "POST",
        body: { code },
        actor: "customer",
        ...options,
      }),

    getSession: (sessionId = null, options = {}) =>
      request(`/session${buildQuery({ session_id: sessionId })}`, options),

    getEvents: (afterOrOptions = 0, options = {}) => {
      if (afterOrOptions && typeof afterOrOptions === "object") {
        const { after = 0, limit = 100, sessionId = null, ...rest } = afterOrOptions;
        return request(`/events${buildQuery({ after, limit, session_id: sessionId })}`, rest);
      }
      const { limit = 100, sessionId = null, ...rest } = options;
      return request(`/events${buildQuery({ after: afterOrOptions, limit, session_id: sessionId })}`, rest);
    },

    getPayments: (sessionId = null, options = {}) =>
      request(`/payments${buildQuery({ session_id: sessionId })}`, options),

    submitPayment: ({ recipientId, amountPaise, operationId }, options = {}) =>
      request("/payments", {
        method: "POST",
        body: {
          recipient_id: recipientId,
          amount_paise: amountPaise,
          operation_id: operationId || generateOperationId(),
        },
        actor: "customer",
        ...options,
      }),

    getPayment: (paymentId, { sessionId = null, ...rest } = {}) =>
      request(
        `/payments/${encodeURIComponent(paymentId)}${buildQuery({ session_id: sessionId })}`,
        rest
      ),

    submitCustomerResponse: (paymentId, { response, operationId }, options = {}) =>
      request(`/payments/${encodeURIComponent(paymentId)}/response`, {
        method: "POST",
        body: {
          response,
          operation_id: operationId || generateOperationId(),
        },
        actor: "customer",
        ...options,
      }),

    reviewPayment: (paymentId, { disposition, note = "", operationId, sessionId = null }, options = {}) =>
      request(`/payments/${encodeURIComponent(paymentId)}/review${buildQuery({ session_id: sessionId })}`, {
        method: "POST",
        body: {
          disposition,
          note: String(note || ""),
          operation_id: operationId || generateOperationId(),
        },
        actor: "operator",
        ...options,
      }),

    bankSummary: (options = {}) =>
      request("/bank-summary", { actor: "operator", ...options }),

    analytics: (options = {}) =>
      request("/analytics", { actor: "operator", ...options }),

    rings: (options = {}) =>
      request("/rings", { actor: "operator", ...options }),

    ringDetail: (clusterId, options = {}) =>
      request(`/rings/${encodeURIComponent(clusterId)}`, { actor: "operator", ...options }),

    explainPayment: (paymentId, { sessionId = null, ...rest } = {}) =>
      request(
        `/explain/${encodeURIComponent(paymentId)}${buildQuery({ session_id: sessionId })}`,
        { actor: "operator", ...rest }
      ),

    securityDemo: ({ kind, operationId }, options = {}) =>
      request("/security-demo", {
        method: "POST",
        body: {
          kind,
          operation_id: operationId || generateOperationId(),
        },
        actor: "operator",
        ...options,
      }),

    // Investigation, Scenario, Case & Audit Methods (Issue #3, Operator-Only)
    getScenarioStatus: (scenarioId, { sessionId = null, ...rest } = {}) =>
      request(
        `/scenarios/${encodeURIComponent(scenarioId)}${buildQuery({ session_id: sessionId })}`,
        { actor: "operator", ...rest }
      ),

    stepScenario: (scenarioId, body, { sessionId = null, ...rest } = {}) =>
      request(
        `/scenarios/${encodeURIComponent(scenarioId)}/step${buildQuery({ session_id: sessionId })}`,
        {
          method: "POST",
          body,
          actor: "operator",
          ...rest,
        }
      ),

    resetScenario: (scenarioId, body, { sessionId = null, ...rest } = {}) =>
      request(
        `/scenarios/${encodeURIComponent(scenarioId)}/reset${buildQuery({ session_id: sessionId })}`,
        {
          method: "POST",
          body,
          actor: "operator",
          ...rest,
        }
      ),

    getScenarioTrace: (scenarioId, { generation = null, sessionId = null, ...rest } = {}) =>
      request(
        `/scenarios/${encodeURIComponent(scenarioId)}/trace${buildQuery({ generation, session_id: sessionId })}`,
        { actor: "operator", ...rest }
      ),

    evaluateScenario: (scenarioId, body, { sessionId = null, ...rest } = {}) =>
      request(
        `/scenarios/${encodeURIComponent(scenarioId)}/evaluate${buildQuery({ session_id: sessionId })}`,
        {
          method: "POST",
          body,
          actor: "operator",
          ...rest,
        }
      ),

    getCase: (caseId, { scenarioId = null, sessionId = null, ...rest } = {}) =>
      request(
        `/cases/${encodeURIComponent(caseId)}${buildQuery({ scenario_id: scenarioId, session_id: sessionId })}`,
        { actor: "operator", ...rest }
      ),

    decideCase: (caseId, body, { sessionId = null, ...rest } = {}) =>
      request(
        `/cases/${encodeURIComponent(caseId)}/decision${buildQuery({ session_id: sessionId })}`,
        {
          method: "POST",
          body,
          actor: "operator",
          ...rest,
        }
      ),

    holdTransaction: (caseId, body, { sessionId = null, ...rest } = {}) =>
      request(
        `/cases/${encodeURIComponent(caseId)}/hold${buildQuery({ session_id: sessionId })}`,
        {
          method: "POST",
          body,
          actor: "operator",
          ...rest,
        }
      ),

    releaseTransaction: (caseId, body, { sessionId = null, ...rest } = {}) =>
      request(
        `/cases/${encodeURIComponent(caseId)}/release${buildQuery({ session_id: sessionId })}`,
        {
          method: "POST",
          body,
          actor: "operator",
          ...rest,
        }
      ),

    getAudit: (params = {}, options = {}) => {
      const {
        verify_chain = true,
        data_context = "SCENARIO_REPLAY",
        scenario_id = null,
        action = null,
        limit = 50,
        offset = 0,
        sessionId = null,
      } = params || {};
      return request(
        `/audit${buildQuery({
          verify_chain,
          data_context,
          scenario_id,
          action,
          limit,
          offset,
          session_id: sessionId,
        })}`,
        { actor: "operator", ...options }
      );
    },
  };
}

/**
 * Coordinated single-loop poller for /demo/v1/events:
 * - One request per steady-state tick (1.5-2s)
 * - No overlapping requests
 * - Reconciles /session and /payments only on init, reconnect, visibility resume, or payment events
 * - Pauses when document.hidden is true
 * - Respects HTTP 429 Retry-After + bounded exponential backoff
 * - Stops cleanly on 401/404 expiration
 */
export function createEventPoller({
  client = demoApi,
  intervalMs = DEFAULT_POLL_INTERVAL_MS,
  sessionId = null,
  initialCursor = 0,
  actor = null,
  onEvents,
  onReconcile,
  onError,
  onExpired,
} = {}) {
  const clampedInterval = Math.min(
    MAX_POLL_INTERVAL_MS,
    Math.max(MIN_POLL_INTERVAL_MS, Number(intervalMs) || DEFAULT_POLL_INTERVAL_MS)
  );

  let running = false;
  let inFlight = false;
  let timerId = null;
  let activeController = null;
  let cursor = Number(initialCursor) || 0;
  let cachedEvents = [];
  let consecutiveFailures = 0;
  let needsReconcile = false;

  function scheduleNext(delayMs) {
    if (!running) return;
    if (timerId !== null) clearTimeout(timerId);
    timerId = setTimeout(tick, delayMs);
  }

  async function reconcileSnapshot(signal) {
    const reqOpts = { signal, ...(actor ? { actor } : {}) };
    const [session, payments] = await Promise.all([
      client.getSession(sessionId, reqOpts),
      client.getPayments(sessionId, reqOpts),
    ]);
    if (typeof onReconcile === "function") {
      onReconcile({ session, payments });
    }
  }

  async function tick() {
    if (!running) return;
    if (inFlight) {
      return;
    }
    if (typeof document !== "undefined" && document.hidden) {
      needsReconcile = true;
      scheduleNext(clampedInterval);
      return;
    }

    inFlight = true;
    activeController = typeof AbortController !== "undefined" ? new AbortController() : null;
    const signal = activeController ? activeController.signal : undefined;
    const reqOpts = { signal, sessionId, ...(actor ? { actor } : {}) };

    try {
      const data = await client.getEvents(cursor, reqOpts);
      const incoming = Array.isArray(data && data.events) ? data.events : [];
      const hasPaymentChange = incoming.some((ev) => RECONCILE_EVENT_TYPES.has(ev.event_type));

      if (needsReconcile || consecutiveFailures > 0 || hasPaymentChange) {
        await reconcileSnapshot(signal);
        needsReconcile = false;
      }
      consecutiveFailures = 0;

      if (incoming.length > 0) {
        const merged = mergeAndDedupeEvents(cachedEvents, incoming);
        cachedEvents = merged.events;
        cursor = Math.max(cursor, merged.cursor);
        if (typeof onEvents === "function") {
          onEvents(merged.events, incoming, cursor);
        }
      } else if (data && typeof data.cursor === "number" && data.cursor > cursor) {
        cursor = data.cursor;
      }

      scheduleNext(clampedInterval);
    } catch (err) {
      if (err && err.name === "AbortError") {
        return;
      }
      const apiErr = err instanceof DemoApiError
        ? err
        : new DemoApiError({ code: "ERR_POLL", message: String(err), retryable: true });

      if (EXPIRED_ERROR_CODES.has(apiErr.code) || apiErr.status === 401 || apiErr.status === 404) {
        stop();
        if (typeof onExpired === "function") {
          onExpired(apiErr);
        }
        return;
      }

      consecutiveFailures += 1;
      needsReconcile = true;
      if (typeof onError === "function") {
        onError(apiErr);
      }
      const expBackoff = Math.min(
        MAX_BACKOFF_MS,
        clampedInterval * Math.pow(2, Math.min(consecutiveFailures, 3))
      );
      const delay = Math.min(MAX_BACKOFF_MS, Math.max(apiErr.retryAfterMs || 0, expBackoff));
      scheduleNext(delay);
    } finally {
      inFlight = false;
    }
  }

  function handleVisibilityChange() {
    if (running && typeof document !== "undefined" && !document.hidden) {
      needsReconcile = true;
      if (!inFlight) {
        if (timerId !== null) clearTimeout(timerId);
        tick();
      }
    }
  }

  function start() {
    if (running) return;
    running = true;
    needsReconcile = true;
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      document.addEventListener("visibilitychange", handleVisibilityChange);
    }
    tick();
  }

  function stop() {
    running = false;
    inFlight = false;
    if (timerId !== null) {
      clearTimeout(timerId);
      timerId = null;
    }
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
    if (typeof document !== "undefined" && typeof document.removeEventListener === "function") {
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    }
  }

  return {
    start,
    stop,
    getCursor: () => cursor,
    resetCursor: (nextCursor = 0) => {
      cursor = Number(nextCursor) || 0;
      cachedEvents = [];
    },
  };
}

export const demoApi = createDemoApiClient();
