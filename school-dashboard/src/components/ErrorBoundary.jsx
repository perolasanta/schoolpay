// src/components/ErrorBoundary.jsx
//
// Wraps the entire app (or sections of it) to catch React render errors.
// Without this, a JS error in any component crashes the whole page silently.
// With this, the error is caught, sent to Sentry, and a fallback UI is shown.
//
// Usage in main.jsx:
//   import ErrorBoundary from './components/ErrorBoundary'
//   <ErrorBoundary>
//     <App />
//   </ErrorBoundary>

import * as Sentry from "@sentry/react";

// Sentry's built-in ErrorBoundary — handles capture automatically
const SentryErrorBoundary = Sentry.ErrorBoundary;

function FallbackUI({ error, resetError }) {
  return (
    <div style={{
      minHeight: "100vh",
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: "#f8fafc",
      fontFamily: "Inter, Arial, sans-serif",
      padding: "2rem",
    }}>
      <div style={{
        maxWidth: 480,
        width: "100%",
        backgroundColor: "#ffffff",
        borderRadius: 12,
        border: "1px solid #e2e8f0",
        padding: "2.5rem",
        textAlign: "center",
        boxShadow: "0 4px 24px rgba(0,0,0,0.06)",
      }}>
        {/* Icon */}
        <div style={{ fontSize: 48, marginBottom: "1rem" }}>⚠️</div>

        {/* Heading */}
        <h2 style={{
          fontSize: "1.25rem",
          fontWeight: 700,
          color: "#1a202c",
          marginBottom: "0.75rem",
        }}>
          Something went wrong
        </h2>

        {/* Message */}
        <p style={{
          fontSize: "0.9rem",
          color: "#64748b",
          lineHeight: 1.6,
          marginBottom: "1.5rem",
        }}>
          An unexpected error occurred. This has been automatically reported
          to our team. Please try refreshing the page.
        </p>

        {/* Error detail (dev only) */}
        {import.meta.env.DEV && error && (
          <pre style={{
            fontSize: "0.75rem",
            color: "#dc2626",
            backgroundColor: "#fef2f2",
            border: "1px solid #fecaca",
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

        {/* Actions */}
        <div style={{ display: "flex", gap: "0.75rem", justifyContent: "center" }}>
          <button
            onClick={resetError}
            style={{
              padding: "0.6rem 1.25rem",
              backgroundColor: "#1B4F8A",
              color: "#ffffff",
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
              backgroundColor: "#f1f5f9",
              color: "#374151",
              border: "1px solid #e2e8f0",
              borderRadius: 6,
              fontSize: "0.875rem",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Go to Dashboard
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
      showDialog={false}   // don't show Sentry's user feedback dialog
    >
      {children}
    </SentryErrorBoundary>
  );
}
