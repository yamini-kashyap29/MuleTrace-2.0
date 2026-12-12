import React from "react";

export default function ErrorBanner({ error, onRetry }) {
  if (!error) return null;
  const message = typeof error === "string" ? error : error.message || "Request failed.";
  const retryable = typeof error === "object" && error !== null ? Boolean(error.retryable) : true;

  return (
    <div className="inv-error" role="alert">
      <span>{message}</span>
      {retryable && onRetry ? (
        <button type="button" className="inv-btn" onClick={onRetry}>
          Retry
        </button>
      ) : null}
    </div>
  );
}
