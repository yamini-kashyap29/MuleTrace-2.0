import React from "react";

export const SCENARIO_CATALOG = [
  {
    id: "SCN-06",
    title: "Follow the money",
    description:
      "Trace a five-step multi-bank mule chain showing retained, reserved, and boundary-exit funds.",
  },
  {
    id: "SCN-05",
    title: "Review suspicious transfer",
    description:
      "Inspect a pending outbound transfer with scenario-fixture risk evidence and analyst-authorized hold.",
  },
  {
    id: "SCN-04",
    title: "Legitimate merchant",
    description:
      "Review a high-activity merchant alert and verify legitimate business activity without account-wide restriction.",
  },
];

export default function ScenarioCards({ selectedScenario, onSelect }) {
  return (
    <div role="radiogroup" aria-label="Live synthetic scenarios" style={{ display: "grid", gap: "0.75rem" }}>
      {SCENARIO_CATALOG.map((scn) => {
        const active = selectedScenario === scn.id;
        return (
          <button
            key={scn.id}
            type="button"
            role="radio"
            aria-checked={active}
            className="inv-card inv-btn"
            style={{
              textAlign: "left",
              justifyContent: "space-between",
              borderColor: active ? "#2563eb" : undefined,
              background: active ? "#eff6ff" : undefined,
            }}
            onClick={() => onSelect(scn.id)}
          >
            <div>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <strong>{scn.id} — {scn.title}</strong>
                <span className="inv-badge inv-badge--info">LIVE SYNTHETIC</span>
              </div>
              <p className="inv-subtitle">{scn.description}</p>
            </div>
          </button>
        );
      })}
    </div>
  );
}
