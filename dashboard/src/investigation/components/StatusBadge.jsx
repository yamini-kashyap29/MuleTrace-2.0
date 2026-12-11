import React from "react";
import { mapStatusDisplay } from "../utils/formatters";

export default function StatusBadge({ status, labelOverride }) {
  const { label, tone } = mapStatusDisplay(status);
  return (
    <span className={`inv-badge inv-badge--${tone}`} role="status">
      <span aria-hidden="true">●</span>
      <span>{labelOverride || label}</span>
    </span>
  );
}
