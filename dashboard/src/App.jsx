import React, { useEffect, useMemo, useRef, useState } from "react";
import AnalyticsPage from "./bank/AnalyticsPage.jsx";
import AlertsPage from "./bank/AlertsPage.jsx";
import BankHome from "./bank/BankHome.jsx";
import PaymentsPage from "./bank/PaymentsPage.jsx";
import SecurityChecks from "./bank/SecurityChecks.jsx";
import { InvestigationPage, AuditPage } from "./investigation/index.js";
import { createEventPoller } from "./shared/demoApi.js";
import { ALLOWED_SCENARIOS } from "./investigation/utils/formatters.js";

const NAV_ITEMS = [
  { path: "/bank", label: "Overview", icon: "home" },
  { path: "/bank/payments", label: "Live transactions", icon: "payments" },
  { path: "/bank/alerts", label: "Fraud & review alerts", icon: "alerts" },
  { path: "/bank/analytics", label: "Technical analytics", icon: "analytics" },
  { path: "/bank/investigate", label: "Investigation", icon: "investigate" },
  { path: "/bank/audit", label: "Audit", icon: "audit" },
];
const INVESTIGATION_API_METHODS = [
  "getScenarioStatus",
  "resetScenario",
  "stepScenario",
  "getScenarioTrace",
  "evaluateScenario",
  "getCase",
  "decideCase",
  "holdTransaction",
  "releaseTransaction",
  "getAudit",
];

function routeFromHash() {
  const path = window.location.hash.replace(/^#/, "").split("?")[0];
  return NAV_ITEMS.some((item) => item.path === path) ? path : "/bank";
}

function Icon({ name }) {
  const paths = {
    home: <><path d="m3 10 9-7 9 7" /><path d="M5 9v11h14V9M9 20v-6h6v6" /></>,
    payments: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 10h18M7 15h4" /></>,
    alerts: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" /></>,
    analytics: <><path d="M4 19V5M4 19h17" /><path d="m7 15 4-4 3 2 6-7" /></>,
    investigate: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 5 5M8 10h5M10.5 7.5v5" /></>,
    audit: <><path d="M7 3h8l4 4v14H7zM15 3v5h5M10 12h6M10 16h6" /></>,
    bank: <><path d="m3 9 9-6 9 6M5 10v8M10 10v8M14 10v8M19 10v8M3 21h18M2 18h20" /></>,
  };
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      {paths[name] || paths.bank}
    </svg>
  );
}

function OperatorAccess({ status, error, onLogin }) {
  const [operatorToken, setOperatorToken] = useState("");

  async function submit(event) {
    event.preventDefault();
    const token = operatorToken;
    setOperatorToken("");
    await onLogin(token);
  }

  return (
    <section className="mt-card mt-operator-access" aria-labelledby="operator-access-title">
      <div>
        <p className="mt-eyebrow">SECURE OPERATOR ACCESS</p>
        <h2 id="operator-access-title">
          {status === "checking" ? "Checking gateway access…" : "Sign in to the demo gateway"}
        </h2>
        <p className="mt-muted-copy">
          Use the configured local demo-operator token. It is sent only to the gateway and is not saved.
        </p>
      </div>
      {status !== "checking" && (
        <form onSubmit={submit} className="mt-operator-form">
          <label htmlFor="operator-token">Demo operator token</label>
          <input
            id="operator-token"
            type="password"
            autoComplete="off"
            value={operatorToken}
            onChange={(event) => setOperatorToken(event.target.value)}
            required
          />
          <button type="submit" className="mt-button" disabled={status === "signing-in"}>
            {status === "signing-in" ? "Signing in…" : "Sign in"}
          </button>
        </form>
      )}
      {error && <p className="mt-inline-error" role="alert">{error}</p>}
      {!error && status === "checking" && <p className="mt-muted-copy">Connecting to the gateway…</p>}
    </section>
  );
}

function PairPhone({ demoApi, enabled, onSessionCreated }) {
  const [pairing, setPairing] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  let pairingUrl = null;
  let pairingUrlInvalid = false;
  if (typeof pairing?.pairing_url === "string") {
    try {
      const parsed = new URL(pairing.pairing_url, window.location.origin);
      if (parsed.protocol === "https:" || parsed.protocol === "http:") pairingUrl = parsed.href;
      else pairingUrlInvalid = true;
    } catch {
      pairingUrlInvalid = true;
    }
  }
  const qrDataUrl = typeof pairing?.pairing_qr_svg === "string"
    && /^\s*<svg(?:\s|>)/i.test(pairing.pairing_qr_svg)
    ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(pairing.pairing_qr_svg)}`
    : null;

  async function createPairing() {
    if (!demoApi || typeof demoApi.createSession !== "function" || loading) return;
    setLoading(true);
    setError("");
    setPairing(null);
    try {
      const result = await demoApi.createSession();
      if (!result || typeof result.session_id !== "string" || !result.session_id) {
        throw new TypeError("The gateway returned an invalid pairing session.");
      }
      setPairing(result);
      onSessionCreated(result.session_id);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Phone pairing could not be created.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <button className="mt-button secondary mt-pair-button" type="button"
        disabled={!enabled || !demoApi || typeof demoApi.createSession !== "function" || loading}
        onClick={createPairing}>
        {loading ? "Creating link…" : "Pair phone"}
      </button>
      {error && <span className="mt-pair-error" role="alert">{error}</span>}
      {pairing && (
        <div className="mt-pairing-panel" role="dialog" aria-label="Pair a synthetic customer phone">
          <button className="mt-pair-close" type="button" aria-label="Close pairing details" onClick={() => setPairing(null)}>×</button>
          <strong>Pair a phone for this synthetic demo</strong>
          {qrDataUrl
            ? <img src={qrDataUrl} alt="One-time phone pairing QR code" />
            : <p className="mt-muted-copy">{pairingUrl ? "QR image unavailable; use the one-time pairing link below." : "QR and valid pairing URL unavailable; pairing cannot continue."}</p>}
          {pairingUrlInvalid && <p className="mt-inline-error" role="alert">The gateway returned an invalid pairing URL.</p>}
          {typeof pairing.pairing_code === "string" && <p>One-time code: <strong>{pairing.pairing_code}</strong></p>}
          {pairingUrl && (
            <a href={pairingUrl} target="_blank" rel="noreferrer">Open pairing URL</a>
          )}
          {typeof pairing.expires_at === "string" && <small>Expires {pairing.expires_at}</small>}
        </div>
      )}
    </>
  );
}

function normalizeItems(payload, keys) {
  if (Array.isArray(payload)) return payload;
  for (const key of keys) {
    if (Array.isArray(payload?.[key])) return payload[key];
  }
  throw new TypeError(`The shared gateway returned an unexpected ${keys[0]} response.`);
}

function mergeEvents(previous, incoming) {
  const byId = new Map(previous.map((event) => [`${event.session_id}:${event.seq}`, event]));
  for (const event of incoming) {
    if (event?.session_id != null && Number.isSafeInteger(event.seq)) {
      byId.set(`${event.session_id}:${event.seq}`, event);
    }
  }
  return [...byId.values()].sort((a, b) => a.seq - b.seq);
}

export default function App({ demoApi = null }) {
  const [route, setRoute] = useState(routeFromHash);
  const [workspace, setWorkspace] = useState(null);
  const [operatorStatus, setOperatorStatus] = useState(demoApi ? "checking" : "required");
  const [operatorError, setOperatorError] = useState("");
  const [events, setEvents] = useState([]);
  const [connection, setConnection] = useState("disconnected");
  const [loadError, setLoadError] = useState("");
  const [selectedPaymentId, setSelectedPaymentId] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const lastSequence = useRef(0);
  const [sessionId, setSessionId] = useState("");
  const [investigationScenarioId, setInvestigationScenarioId] = useState(ALLOWED_SCENARIOS[0]);

  useEffect(() => {
    const updateRoute = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", updateRoute);
    return () => window.removeEventListener("hashchange", updateRoute);
  }, []);

  useEffect(() => {
    if (!demoApi || typeof demoApi.getSession !== "function") {
      setOperatorStatus("required");
      setOperatorError("The shared demo gateway client is unavailable.");
      setWorkspace(null);
      return undefined;
    }
    let active = true;
    demoApi.getSession().then((session) => {
      if (!active) return;
      if (session?.role !== "operator") {
        setOperatorStatus("required");
        setOperatorError("");
        return;
      }
      setOperatorStatus("authenticated");
      setOperatorError("");
    }).catch((error) => {
      if (!active) return;
      setOperatorStatus("required");
      setOperatorError(error?.status === 401
        ? ""
        : error instanceof Error ? error.message : "The demo gateway could not be reached.");
    });
    return () => { active = false; };
  }, [demoApi]);

  useEffect(() => {
    if (!demoApi || operatorStatus !== "authenticated") {
      setConnection("disconnected");
      setEvents([]);
      setLoadError("");
      return undefined;
    }
    if (typeof demoApi.getSession !== "function"
      || typeof demoApi.getPayments !== "function"
      || typeof demoApi.getEvents !== "function") {
      setConnection("error");
      setLoadError("The shared gateway client does not expose the documented session methods.");
      return undefined;
    }

    let active = true;
    setConnection("connecting");
    const poller = createEventPoller({
      client: demoApi,
      sessionId: sessionId || null,
      initialCursor: lastSequence.current,
      onReconcile: ({ session, payments: paymentResult }) => {
        if (!active) return;
        setWorkspace((current) => ({
          ...current,
          session,
          payments: normalizeItems(paymentResult, ["payments", "items"]),
        }));
        setConnection("connected");
        setLoadError("");
      },
      onEvents: (_merged, incoming, cursor) => {
        if (!active) return;
        lastSequence.current = cursor;
        setEvents((current) => mergeEvents(current, incoming));
      },
      onError: (error) => {
        if (!active) return;
        setConnection("error");
        setLoadError(error.message);
      },
      onExpired: (error) => {
        if (!active) return;
        setConnection("error");
        setLoadError(error.message);
        if (error.status === 401) {
          setOperatorStatus("required");
          setOperatorError(error.message);
        } else {
          setSessionId("");
          lastSequence.current = 0;
        }
      },
    });
    poller.start();
    demoApi.bankSummary().then((bankSummary) => {
      if (active) setWorkspace((current) => ({ ...current, bankSummary }));
    }).catch((error) => {
      if (active) {
        setLoadError(error instanceof Error ? error.message : "Bank aggregates are unavailable.");
      }
    });
    return () => {
      active = false;
      poller.stop();
    };
  }, [demoApi, operatorStatus, sessionId, refreshKey]);

  async function login(operatorToken) {
    if (!demoApi || !operatorToken || operatorStatus === "signing-in") return;
    setOperatorStatus("signing-in");
    setOperatorError("");
    try {
      await demoApi.operatorLogin(operatorToken);
      setOperatorStatus("authenticated");
      setOperatorError("");
    } catch (error) {
      setOperatorStatus("required");
      setOperatorError(error instanceof Error ? error.message : "Operator sign-in failed.");
    }
  }

  async function logout() {
    try {
      await demoApi.operatorLogout();
      setOperatorStatus("required");
      setOperatorError("");
      setSessionId("");
      setWorkspace(null);
      setEvents([]);
      lastSequence.current = 0;
    } catch (error) {
      setOperatorError(error instanceof Error ? error.message : "Operator sign-out failed.");
    }
  }

  function handleSessionCreated(nextSessionId) {
    setSessionId(nextSessionId);
    setEvents([]);
    lastSequence.current = 0;
    setSelectedPaymentId("");
  }

  const payments = workspace?.payments || [];
  const selectedPayment = useMemo(
    () => payments.find((payment) => payment.payment_id === selectedPaymentId) || null,
    [payments, selectedPaymentId],
  );
  const pageProps = {
    connection,
    operatorStatus,
    events,
    payments,
    selectedPayment,
    selectedPaymentId,
    onSelectPayment: setSelectedPaymentId,
    onRefresh: () => setRefreshKey((value) => value + 1),
    session: workspace?.session || null,
    bankSummary: workspace?.bankSummary || null,
    demoApi: operatorStatus === "authenticated" ? demoApi : null,
  };
  const activeItem = NAV_ITEMS.find((item) => item.path === route) || NAV_ITEMS[0];
  const activeDemoApi = operatorStatus === "authenticated" ? demoApi : null;
  const investigationApiReady = INVESTIGATION_API_METHODS.every(
    (method) => typeof activeDemoApi?.[method] === "function",
  );

  function navigate(path) {
    window.location.hash = path;
  }

  return (
    <div className="mt-app">
      <aside className="mt-sidebar">
        <a className="mt-brand" href="#/bank" aria-label="MuleTrace bank command centre">
          <span className="mt-brand-mark"><Icon name="bank" /></span>
          <span><strong>MuleTrace</strong><small>COMMAND CENTRE</small></span>
        </a>
        <div className="mt-nav-label">WORKSPACE</div>
        <nav className="mt-nav" aria-label="Bank workspace">
          {NAV_ITEMS.map((item) => (
            <a key={item.path} href={`#${item.path}`} className={route === item.path ? "is-active" : ""}>
              <Icon name={item.icon} />
              <span>{item.label}</span>
              {item.path === "/bank/alerts" && pageProps.events.some((event) => event.event_type === "REVIEW_NOTICE")
                && <i className="mt-nav-dot" aria-label="Review notice" />}
            </a>
          ))}
        </nav>
        <div className="mt-sidebar-bottom">
          <span className="mt-demo-chip"><i /> Synthetic demo</span>
          <p>All payments and bank data shown here are synthetic.</p>
        </div>
      </aside>

      <div className="mt-main">
        <header className="mt-topbar">
          <div className="mt-mobile-brand"><Icon name="bank" /><strong>MuleTrace</strong></div>
          <div className="mt-breadcrumb">Bank operations <span>/</span> {activeItem.label}</div>
          <div className="mt-topbar-actions">
            <PairPhone
              demoApi={demoApi}
              enabled={operatorStatus === "authenticated"}
              onSessionCreated={handleSessionCreated}
            />
            {operatorStatus === "authenticated" && (
              <button type="button" className="mt-text-button" onClick={logout}>Sign out</button>
            )}
            <div className={`mt-connection status-${connection}`} role="status">
              <i />
              {operatorStatus === "required" || operatorStatus === "signing-in"
                ? "Sign-in required"
                : connection === "connected"
                  ? "Connected"
                  : connection === "connecting"
                    ? "Connecting"
                    : connection === "error"
                      ? "Connection issue"
                      : "Gateway not connected"}
            </div>
          </div>
        </header>
        {loadError && (
          <div className="mt-error-banner" role="alert">
            <span>{loadError}</span>
            <button type="button" onClick={pageProps.onRefresh}>Retry</button>
          </div>
        )}
        {operatorStatus !== "authenticated" && (
          <OperatorAccess status={operatorStatus} error={operatorError} onLogin={login} />
        )}
        {!demoApi && (
          <div className="mt-integration-notice" role="status">
            <strong>Waiting for the shared demo gateway</strong>
            <span>Live payments, bank aggregates and security checks appear here when the gateway client is connected. No sample transactions are substituted.</span>
          </div>
        )}

        <main className="mt-content">
          {route === "/bank" && <BankHome {...pageProps} onNavigate={navigate} />}
          {route === "/bank/payments" && <PaymentsPage {...pageProps} />}
          {route === "/bank/alerts" && <AlertsPage {...pageProps} />}
          {route === "/bank/analytics" && <AnalyticsPage demoApi={activeDemoApi} />}
          {route === "/bank/investigate" && activeDemoApi && !investigationApiReady && (
            <IntegrationRoute title="Investigation" owner="Investigation gateway adapter pending">
              The current shared gateway exposes payment-session APIs, but not the scenario, case, intervention,
              or audit routes required here. No investigation data or actions are simulated.
            </IntegrationRoute>
          )}
          {route === "/bank/investigate" && (!activeDemoApi || investigationApiReady) && (
            <InvestigationPage
              sessionId={workspace?.session?.session_id || null}
              selectedPaymentId={selectedPaymentId || null}
              scenarioId={investigationScenarioId}
              onScenarioChange={setInvestigationScenarioId}
              apiClient={activeDemoApi}
            />
          )}
          {route === "/bank/audit" && activeDemoApi && typeof activeDemoApi.getAudit !== "function" && (
            <IntegrationRoute title="Audit" owner="Audit gateway adapter pending">
              The current shared gateway does not publish an audit-read route. This view remains unavailable until
              the agreed investigation adapter is integrated.
            </IntegrationRoute>
          )}
          {route === "/bank/audit" && (!activeDemoApi || typeof activeDemoApi.getAudit === "function") && (
            <AuditPage
              sessionId={workspace?.session?.session_id || null}
              selectedPaymentId={selectedPaymentId || null}
              dataContext="SCENARIO_REPLAY"
              scenarioId={investigationScenarioId}
              apiClient={activeDemoApi}
            />
          )}

          {route === "/bank" && operatorStatus === "authenticated" && <SecurityChecks demoApi={demoApi} />}
        </main>
      </div>
    </div>
  );
}

function IntegrationRoute({ title, owner, children }) {
  return (
    <section className="mt-page">
      <div className="mt-page-heading">
        <div><p className="mt-eyebrow">BANK OPERATIONS</p><h1>{title}</h1></div>
      </div>
      <div className="mt-card mt-integration-card">
        <span className="mt-integration-icon"><Icon name="investigate" /></span>
        <div><h2>{owner}</h2><p>{children}</p></div>
        <span className="mt-badge neutral">Integration pending</span>
      </div>
    </section>
  );
}
