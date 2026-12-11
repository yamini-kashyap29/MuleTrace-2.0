import React, { useEffect, useState } from "react";
import { DemoApiError, createDemoApiClient } from "../shared/demoApi.js";
import "./mobile.css";

const customerClient = createDemoApiClient({ actorHint: "customer" });

function extractCodeFromHash() {
  if (typeof window === "undefined") return "";
  const hash = window.location.hash || "";
  const qIdx = hash.indexOf("?");
  if (qIdx === -1) return "";
  const params = new URLSearchParams(hash.slice(qIdx + 1));
  return (params.get("code") || "").trim();
}

function stripCodeFromUrl() {
  if (typeof window === "undefined") return;
  if (window.location.hash.includes("code=")) {
    const baseHash = window.location.hash.split("?")[0] || "#/pair";
    window.history.replaceState(null, "", `${window.location.pathname}${baseHash}`);
  }
}

export default function PairScreen({ onPaired } = {}) {
  const [code, setCode] = useState(() => extractCodeFromHash());
  const [status, setStatus] = useState({
    kind: "info",
    text: "Scan the pairing QR on the bank laptop or enter the one-time code.",
  });
  const [busy, setBusy] = useState(false);

  async function redeemCode(rawCode) {
    const trimmed = (rawCode || "").trim();
    if (!trimmed) {
      setStatus({ kind: "err", text: "Enter the pairing code displayed on the bank laptop." });
      return;
    }

    setBusy(true);
    setStatus({ kind: "info", text: "Verifying one-time pairing code…" });
    try {
      const paired = await customerClient.pair(trimmed);
      stripCodeFromUrl();
      setCode("");
      setStatus({ kind: "ok", text: "Device paired to isolated synthetic session." });
      if (typeof onPaired === "function") {
        onPaired(paired);
      }
    } catch (err) {
      stripCodeFromUrl();
      const apiErr = err instanceof DemoApiError ? err : new DemoApiError({ message: String(err) });
      let text = apiErr.message;
      if (apiErr.code === "ERR_PAIR_CODE_EXPIRED") {
        text = "This pairing code has expired. Generate a fresh QR code on the bank laptop.";
      } else if (apiErr.code === "ERR_PAIR_CODE_USED") {
        text = "This one-time pairing code was already redeemed. Generate a new code on the laptop.";
      }
      setStatus({ kind: "err", text });
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const initial = extractCodeFromHash();
    if (initial) {
      redeemCode(initial);
    }
  }, []);

  return (
    <div className="mp-root">
      <div className="mp-shell">
        <div className="mp-topbar">
          <div className="mp-brand-row">
            <div className="mp-brand">
              <div className="mp-logo">M</div>
              <div>
                <h1 className="mp-h1">MulePay</h1>
              </div>
            </div>
            <span className="mp-demo-pill">SYNTHETIC DEMO</span>
          </div>
          <div className="mp-persona-meta">
            No real UPI, PIN, or live bank accounts. Private-network demonstration only.
          </div>
        </div>

        <div className="mp-card">
          <h2 className="mp-h2">Connect Your Phone</h2>
          <p className="mp-subtext">
            Enter the one-time code from the laptop operator console to open your scoped demo session.
          </p>

          <div className={`mp-banner ${status.kind}`} role="status" style={{ marginTop: 12 }}>
            {status.text}
          </div>

          <label htmlFor="mp-pair-code" className="mp-label">
            One-Time Pairing Code
          </label>
          <input
            id="mp-pair-code"
            className="mp-text-input"
            type="text"
            autoComplete="off"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder="Paste pairing code"
            disabled={busy}
          />
          <button
            type="button"
            className="mp-btn mp-btn-primary"
            disabled={busy}
            onClick={() => redeemCode(code)}
          >
            {busy ? "Connecting…" : "Pair Device"}
          </button>
        </div>
      </div>
    </div>
  );
}
