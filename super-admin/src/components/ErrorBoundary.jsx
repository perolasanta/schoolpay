// super-admin/src/components/ErrorBoundary.jsx
//
// Wraps the super-admin app to catch render errors and report to Sentry.

import * as Sentry from "@sentry/react";

const SentryErrorBoundary = Sentry.ErrorBoundary;

function FallbackUI({ error, resetError }) {
  return (
    <div style={{
      minHeight: "100vh",
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: "#0f172a",
      color: "#e2e8f0",
      fontFamily: "Inter, Arial, sans-serif",
      padding: "2rem",
    }}>
      <div style={{
        maxWidth: 520,
        width: "100%",
        backgroundColor: "#111827",
        borderRadius: 12,
        border: "1px solid #1f2937",
        padding: "2.5rem",
        textAlign: "center",
        boxShadow: "0 10px 30px rgba(0,0,0,0.35)",
      }}>
        <div style={{ fontSize: 46, marginBottom: "0.75rem" }}>⚠️</div>
        <h2 style={{
          fontSize: "1.2rem",
          fontWeight: 700,
          color: "#f8fafc",
          marginBottom: "0.75rem",
        }}>
          Admin UI Error
        </h2>
        <p style={{
          fontSize: "0.9rem",
          color: "#94a3b8",
          lineHeight: 1.6,
          marginBottom: "1.5rem",
        }}>
          Something broke in the admin panel. This was reported automatically.
          Please refresh or try again.
        </p>

        {import.meta.env.DEV && error && (
          <pre style={{
            fontSize: "0.75rem",
            color: "#fecaca",
            backgroundColor: "#1f2937",
            border: "1px solid #334155",
            borderRadius: 6,
            padding: "0.75rem",
            textAlign: "left",
            overflowX: "auto",
            marginBottom: "1.5rem",
            whiteSpace: "pre-wrap",
          }}>
            {error.message}
          </pre>
        )}

        <div style={{ display: "flex", gap: "0.75rem", justifyContent: "center" }}>
          <button
            onClick={resetError}
            style={{
              padding: "0.6rem 1.25rem",
              backgroundColor: "#f59e0b",
              color: "#0f172a",
              border: "none",
              borderRadius: 6,
              fontSize: "0.875rem",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Try Again
          </button>
          <button
            onClick={() => window.location.href = "/"}
            style={{
              padding: "0.6rem 1.25rem",
              backgroundColor: "#0f172a",
              color: "#e2e8f0",
              border: "1px solid #334155",
              borderRadius: 6,
              fontSize: "0.875rem",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Go Home
          </button>
        </div>
      </div>
    </div>
  );
}

export default function ErrorBoundary({ children }) {
  return (
    <SentryErrorBoundary
      fallback={({ error, resetError }) => (
        <FallbackUI error={error} resetError={resetError} />
      )}
      showDialog={false}
    >
      {children}
    </SentryErrorBoundary>
  );
}
