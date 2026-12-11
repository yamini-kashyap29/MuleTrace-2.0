import React from "react";

export default function EmptyState({ title, description }) {
  return (
    <div className="inv-empty" role="status">
      <strong>{title}</strong>
      {description ? <p style={{ margin: "0.25rem 0 0" }}>{description}</p> : null}
    </div>
  );
}
