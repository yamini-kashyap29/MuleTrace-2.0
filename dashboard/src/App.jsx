import React, { useEffect, useMemo, useRef, useState } from "react";
import AnalyticsPage from "./bank/AnalyticsPage.jsx";
import AlertsPage from "./bank/AlertsPage.jsx";
import BankHome from "./bank/BankHome.jsx";
import PaymentsPage from "./bank/PaymentsPage.jsx";
import SecurityChecks from "./bank/SecurityChecks.jsx";
import { InvestigationPage, AuditPage } from "./investigation/index.js";

const NAV_ITEMS = [
  { path: "/bank", label: "Overview", icon: "home" },
  { path: "/bank/payments", label: "Live transactions", icon: "payments" },
  { path: "/bank/alerts", label: "Fraud & review alerts", icon: "alerts" },
  { path: "/bank/analytics", label: "Technical analytics", icon: "analytics" },
  { path: "/bank/investigate", label: "Investigation", icon: "investigate" },
  { path: "/bank/audit", label: "Audit", icon: "audit" },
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

function PairPhone({ demoApi }) {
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
  const qrDataUrl = typeof pairing?.qr_data_url === "string"
    && /^data:image\/(?:png|jpeg|webp);base64,/i.test(pairing.qr_data_url)
    ? pairing.qr_data_url
    : null;

  async function createPairing() {
    if (!demoApi || typeof demoApi.createSession !== "function" || loading) return;
    setLoading(true);
    setError("");
    setPairing(null);
    try {
      const result = await demoApi.createSession();
      if (!result || typeof result !== "object") {
        throw new TypeError("The gateway returned an invalid pairing response.");
      }
      setPairing(result);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Phone pairing could not be created.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <button className="mt-button secondary mt-pair-button" type="button"
        disabled={!demoApi || typeof demoApi.createSession !== "function" || loading}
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
  const [events, setEvents] = useState([]);
  const [connection, setConnection] = useState("disconnected");
  const [loadError, setLoadError] = useState("");
  const [selectedPaymentId, setSelectedPaymentId] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const lastSequence = useRef(0);
  const activeSessionId = useRef("");

  useEffect(() => {
    const updateRoute = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", updateRoute);
    return () => window.removeEventListener("hashchange", updateRoute);
  }, []);

  useEffect(() => {
    if (!demoApi) {
      setWorkspace(null);
      setEvents([]);
      setConnection("disconnected");
      setLoadError("");
      activeSessionId.current = "";
      lastSequence.current = 0;
      return undefined;
    }
    if (
      typeof demoApi.session !== "function"
      || typeof demoApi.payments !== "function"
      || typeof demoApi.events !== "function"
      || typeof demoApi.bankSummary !== "function"
    ) {
      setConnection("disconnected");
      setLoadError("The shared demo API client does not yet expose the required bank session methods.");
      return undefined;
    }

    let active = true;
    let timer;
    const load = async () => {
      if (document.visibilityState === "hidden") return;
      try {
        const session = await demoApi.session();
        if (typeof session?.session_id !== "string" || !session.session_id) {
          throw new TypeError("The shared gateway returned no active session identifier.");
        }
        if (activeSessionId.current && activeSessionId.current !== session.session_id) {
          lastSequence.current = 0;
          setEvents([]);
        }
        activeSessionId.current = session.session_id;
        const [paymentsResult, eventResult, bankSummary] = await Promise.all([
          demoApi.payments(),
          demoApi.events({ after: lastSequence.current }),
          demoApi.bankSummary(),
        ]);
        if (!active) return;
        const incomingEvents = normalizeItems(eventResult, ["items", "events"]);
        if (incomingEvents.some((event) => event?.session_id !== session.session_id || !Number.isSafeInteger(event.seq))) {
          throw new TypeError("The shared gateway returned an event outside the active session contract.");
        }
        if (Number.isSafeInteger(eventResult?.cursor)) lastSequence.current = eventResult.cursor;
        for (const event of incomingEvents) {
          if (Number.isSafeInteger(event?.seq)) {
            lastSequence.current = Math.max(lastSequence.current, event.seq);
          }
        }
        setEvents((current) => mergeEvents(current, incomingEvents));
        setWorkspace({
          session,
          payments: normalizeItems(paymentsResult, ["items", "payments"]),
          bankSummary,
        });
        setConnection("connected");
        setLoadError("");
      } catch (error) {
        if (!active) return;
        setConnection("error");
        setLoadError(error instanceof Error ? error.message : "The demo service could not be reached.");
      }
    };

    const poll = () => {
      void load().finally(() => {
        if (active) timer = window.setTimeout(poll, 1500);
      });
    };
    void load().finally(() => {
      if (active) timer = window.setTimeout(poll, 1500);
    });
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [demoApi, refreshKey]);

  const payments = workspace?.payments || [];
  const selectedPayment = useMemo(
    () => payments.find((payment) => payment.payment_id === selectedPaymentId) || null,
    [payments, selectedPaymentId],
  );
  const pageProps = {
    connection,
    events,
    payments,
    selectedPayment,
    selectedPaymentId,
    onSelectPayment: setSelectedPaymentId,
    onRefresh: () => setRefreshKey((value) => value + 1),
    session: workspace?.session || null,
    bankSummary: workspace?.bankSummary || null,
    demoApi,
  };
  const activeItem = NAV_ITEMS.find((item) => item.path === route) || NAV_ITEMS[0];
  const activeDemoApi = connection === "connected" ? demoApi : null;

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
            <PairPhone demoApi={demoApi} />
            <div className={`mt-connection status-${connection}`} role="status">
              <i />
              {connection === "connected" ? "Connected" : connection === "error" ? "Connection issue" : "Gateway not connected"}
            </div>
          </div>
        </header>
        {loadError && (
          <div className="mt-error-banner" role="alert">
            <span>{loadError}</span>
            <button type="button" onClick={pageProps.onRefresh}>Retry</button>
          </div>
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
          {route === "/bank/analytics" && <AnalyticsPage />}
          {route === "/bank/investigate" && (
            <InvestigationPage
              sessionId={workspace?.session?.session_id || null}
              selectedPaymentId={selectedPaymentId || null}
              apiClient={activeDemoApi}
            />
          )}
          {route === "/bank/audit" && (
            <AuditPage
              sessionId={workspace?.session?.session_id || null}
              selectedPaymentId={selectedPaymentId || null}
              dataContext="SCENARIO_REPLAY"
              scenarioId={null}
              apiClient={activeDemoApi}
            />
          )}

          {route === "/bank" && <SecurityChecks demoApi={demoApi} />}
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
