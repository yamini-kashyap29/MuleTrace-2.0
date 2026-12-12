/**
 * TEMPORARY operator-only runnable Investigation & Audit entry.
 * Removable once Ganavi registers /#/bank/investigate and /#/bank/audit in App.jsx.
 * Uses Raksha's actual InvestigationPage and AuditPage components and the
 * existing authenticated /demo/v1 operator gateway session.
 */

import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import InvestigationPage from "./InvestigationPage.jsx";
import AuditPage from "./AuditPage.jsx";
import { createDemoApiClient, DemoApiError } from "../shared/demoApi.js";

const operatorClient = createDemoApiClient({ actorHint: "operator" });

function parseRoute() {
  const rawHash = (typeof window !== "undefined" ? window.location.hash : "") || "#/bank/investigate";
  const path = rawHash.startsWith("#") ? rawHash.slice(1).split("?")[0] : rawHash;
  if (path.startsWith("/bank/audit")) {
    return "audit";
  }
  return "investigate";
}

function TemporaryInvestigationShell() {
  const [route, setRoute] = useState(() => parseRoute());
  const [session, setSession] = useState(null);
  const [checking, setChecking] = useState(true);
  const [authError, setAuthError] = useState(null);
  const [tokenInput, setTokenInput] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);

  const [auditContext, setAuditContext] = useState("SCENARIO_REPLAY");
  const [auditScenario, setAuditScenario] = useState("SCN-06");

  async function verifyOperatorSession() {
    setChecking(true);
    setAuthError(null);
    try {
      const sess = await operatorClient.getSession();
      if (sess && sess.role === "operator") {
        setSession(sess);
      } else {
        setSession(null);
      }
    } catch (err) {
      setSession(null);
      if (err instanceof DemoApiError && err.status !== 401) {
        setAuthError(err.message);
      }
    } finally {
      setChecking(false);
    }
  }

  useEffect(() => {
    verifyOperatorSession();
    function onHashChange() {
      setRoute(parseRoute());
    }
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  async function handleLogin(evt) {
    evt.preventDefault();
    if (!tokenInput.trim() || loginBusy) return;
    setLoginBusy(true);
    setAuthError(null);
    try {
      await operatorClient.operatorLogin(tokenInput.trim());
      setTokenInput("");
      await verifyOperatorSession();
    } catch (err) {
      setAuthError(err instanceof DemoApiError ? err.message : String(err));
    } finally {
      setLoginBusy(false);
    }
  }

  async function handleLogout() {
    await operatorClient.operatorLogout().catch(() => null);
    setSession(null);
  }

  return (
    <div style={{ minHeight: "100vh", background: "#f8fafc", color: "#0f172a" }}>
      <nav
        aria-label="Temporary Investigation Shell"
        style={{
          background: "#0f172a",
          color: "#f8fafc",
          padding: "0.75rem 1.25rem",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "1rem",
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
          <strong style={{ fontSize: "1rem" }}>MuleTrace 2.0 · Investigation Entry</strong>
          <span
            style={{
              fontSize: "0.75rem",
              padding: "0.15rem 0.5rem",
              borderRadius: "9999px",
              background: "#1e293b",
              border: "1px solid #334155",
              color: "#cbd5e1",
            }}
          >
            Temporary Operator Harness (Loopback Only)
          </span>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
          <button
            type="button"
            className="inv-btn"
            style={{
              background: route === "investigate" ? "#2563eb" : "#1e293b",
              color: "#ffffff",
              borderColor: route === "investigate" ? "#3b82f6" : "#334155",
            }}
            onClick={() => {
              window.location.hash = "#/bank/investigate";
            }}
          >
            Investigation
          </button>
          <button
            type="button"
            className="inv-btn"
            style={{
              background: route === "audit" ? "#2563eb" : "#1e293b",
              color: "#ffffff",
              borderColor: route === "audit" ? "#3b82f6" : "#334155",
            }}
            onClick={() => {
              window.location.hash = "#/bank/audit";
            }}
          >
            Audit &amp; Integrity
          </button>
          <a
            href="/stage1-test"
            className="inv-btn"
            style={{
              background: "#1e293b",
              color: "#e2e8f0",
              borderColor: "#334155",
              textDecoration: "none",
            }}
          >
            QR Pairing Console
          </a>
          {session && (
            <button
              type="button"
              className="inv-btn"
              style={{ background: "#334155", color: "#ffffff", borderColor: "#475569" }}
              onClick={handleLogout}
            >
              Sign Out
            </button>
          )}
        </div>
      </nav>

      {checking ? (
        <div className="inv-page">
          <div className="inv-card">Verifying operator gateway session…</div>
        </div>
      ) : !session ? (
        <div className="inv-page" style={{ maxWidth: 480, marginTop: "2rem" }}>
          <form className="inv-card" onSubmit={handleLogin} style={{ display: "grid", gap: "0.75rem" }}>
            <h1 className="inv-title">Operator Authentication Required</h1>
            <p className="inv-subtitle">
              Sign in with your local gateway operator token (<code>MULETRACE_DEMO_OPERATOR_TOKEN</code>)
              on loopback to access Issue #3 Investigation &amp; Audit routes.
            </p>
            {authError && <div className="inv-error">{authError}</div>}
            <label htmlFor="inv-op-token" style={{ fontSize: "0.8125rem", fontWeight: 600 }}>
              Operator Token
            </label>
            <input
              id="inv-op-token"
              type="password"
              autoComplete="off"
              className="inv-btn"
              style={{ textAlign: "left", justifyContent: "flex-start" }}
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="Enter MULETRACE_DEMO_OPERATOR_TOKEN"
              disabled={loginBusy}
            />
            <button
              type="submit"
              className="inv-btn"
              style={{ background: "#2563eb", color: "#ffffff", borderColor: "#1d4ed8" }}
              disabled={loginBusy}
            >
              {loginBusy ? "Signing In…" : "Sign In as Operator"}
            </button>
          </form>
        </div>
      ) : route === "audit" ? (
        <>
          <div className="inv-page" style={{ paddingBottom: 0 }}>
            <div className="inv-card" style={{ display: "flex", gap: "0.75rem", alignItems: "center", flexWrap: "wrap" }}>
              <strong style={{ fontSize: "0.875rem" }}>Audit Scope:</strong>
              <select
                aria-label="Audit data context"
                className="inv-btn"
                value={auditContext}
                onChange={(e) => setAuditContext(e.target.value)}
              >
                <option value="SCENARIO_REPLAY">SCENARIO_REPLAY</option>
                <option value="PRIMARY_SYNTHETIC">PRIMARY_SYNTHETIC</option>
              </select>
              {auditContext === "SCENARIO_REPLAY" && (
                <select
                  aria-label="Audit scenario selector"
                  className="inv-btn"
                  value={auditScenario}
                  onChange={(e) => setAuditScenario(e.target.value)}
                >
                  <option value="SCN-06">SCN-06</option>
                  <option value="SCN-05">SCN-05</option>
                  <option value="SCN-04">SCN-04</option>
                </select>
              )}
            </div>
          </div>
          <AuditPage
            sessionId={session.session_id}
            dataContext={auditContext}
            scenarioId={auditContext === "SCENARIO_REPLAY" ? auditScenario : null}
            apiClient={operatorClient}
          />
        </>
      ) : (
        <InvestigationPage
          sessionId={session.session_id}
          userRole="OPERATOR"
          apiClient={operatorClient}
        />
      )}
    </div>
  );
}

export default TemporaryInvestigationShell;

if (typeof document !== "undefined") {
  const el = document.getElementById("muletrace-investigation-root");
  if (el) {
    createRoot(el).render(<TemporaryInvestigationShell />);
  }
}
