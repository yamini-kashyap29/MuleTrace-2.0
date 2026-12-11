import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import PairScreen from "./PairScreen.jsx";
import PaymentPage from "./PaymentPage.jsx";
import PassportPage from "./PassportPage.jsx";

function parseHashRoute() {
  const rawHash = (typeof window !== "undefined" ? window.location.hash : "") || "#/pay";
  const withoutPound = rawHash.startsWith("#") ? rawHash.slice(1) : rawHash;
  const pathOnly = withoutPound.split("?")[0] || "/pay";

  if (pathOnly.startsWith("/pair")) {
    return { route: "pair", paymentId: null };
  }
  if (pathOnly.startsWith("/passport")) {
    const parts = pathOnly.split("/").filter(Boolean);
    return { route: "passport", paymentId: parts[1] ? decodeURIComponent(parts[1]) : null };
  }
  return { route: "pay", paymentId: null };
}

function ScopedMobileRouter() {
  const [loc, setLoc] = useState(() => parseHashRoute());

  useEffect(() => {
    function onHashChange() {
      setLoc(parseHashRoute());
    }
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  if (loc.route === "pair") {
    return (
      <PairScreen
        onPaired={() => {
          window.location.hash = "#/pay";
        }}
      />
    );
  }

  if (loc.route === "passport") {
    return (
      <PassportPage
        selectedPaymentId={loc.paymentId}
        onBack={() => {
          window.location.hash = "#/pay";
        }}
        onSelectPayment={(pid) => {
          window.location.hash = `#/passport/${encodeURIComponent(pid)}`;
        }}
      />
    );
  }

  return (
    <PaymentPage
      onOpenPassport={(pid) => {
        window.location.hash = pid ? `#/passport/${encodeURIComponent(pid)}` : "#/passport";
      }}
    />
  );
}

export default ScopedMobileRouter;

// Auto-mount only when loaded from the standalone scoped mobile entry HTML
if (typeof document !== "undefined") {
  const mountEl = document.getElementById("mulepay-mobile-root");
  if (mountEl) {
    createRoot(mountEl).render(<ScopedMobileRouter />);
  }
}
