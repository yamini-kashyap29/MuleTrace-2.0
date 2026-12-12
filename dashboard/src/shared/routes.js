export const BANK_NAV_ITEMS = [
  { path: "/bank", label: "Overview", icon: "home" },
  { path: "/bank/payments", label: "Live transactions", icon: "payments" },
  { path: "/bank/alerts", label: "Fraud & review alerts", icon: "alerts" },
  { path: "/bank/analytics", label: "Technical analytics", icon: "analytics" },
  { path: "/bank/investigate", label: "Investigation", icon: "investigate" },
  { path: "/bank/audit", label: "Audit", icon: "audit" },
];

export function parseHashRoute(
  hashValue = typeof window !== "undefined" ? window.location.hash : ""
) {
  const raw = String(hashValue || "").replace(/^#/, "").split("?")[0];
  const path = raw.startsWith("/") ? raw : `/${raw}`;

  if (path === "/pair") {
    return { mode: "customer", path: "/pair", paymentId: null };
  }
  if (path === "/pay") {
    return { mode: "customer", path: "/pay", paymentId: null };
  }
  if (path === "/passport" || path.startsWith("/passport/")) {
    const parts = path.split("/").filter(Boolean);
    let paymentId = null;
    if (parts[1]) {
      try {
        paymentId = decodeURIComponent(parts[1]);
      } catch {
        paymentId = parts[1];
      }
    }
    return { mode: "customer", path: "/passport", paymentId };
  }

  return {
    mode: "bank",
    path: BANK_NAV_ITEMS.some((item) => item.path === path) ? path : "/bank",
    paymentId: null,
  };
}
