// super-admin/src/lib/sentry.js
//
// Sentry initialization for SchoolPay Super Admin (React).
// Import and call initSentry() once in main.jsx before rendering.
//
// Install:
//   npm install @sentry/react
//
// Environment variables (passed as build args):
//   VITE_SUPERADMIN_SENTRY_DSN=https://xxx@oXXX.ingest.sentry.io/XXXX
//   VITE_SUPERADMIN_SENTRY_ENVIRONMENT=production
//   VITE_APP_VERSION=1.0.0

import * as Sentry from "@sentry/react";

export function initSentry() {
  if (!import.meta.env.VITE_SUPERADMIN_SENTRY_DSN) {
    return;
  }

  Sentry.init({
    dsn: import.meta.env.VITE_SUPERADMIN_SENTRY_DSN,
    environment: import.meta.env.VITE_SUPERADMIN_SENTRY_ENVIRONMENT || "production",
    release: import.meta.env.VITE_APP_VERSION || "1.0.0",
    integrations: [
      Sentry.breadcrumbsIntegration({
        console: true,
        fetch: true,
        xhr: false,
      }),
    ],
    tracesSampleRate: 0.1,
    sampleRate: 1.0,
    sendDefaultPii: false,
    allowUrls: [
      /https:\/\/admin\.schoolpay\.com\.ng/,
    ],
    ignoreErrors: [
      "ResizeObserver loop limit exceeded",
      "ResizeObserver loop completed",
      "Network request failed",
      "Load failed",
      /ChunkLoadError/,
      /Loading chunk \d+ failed/,
    ],
  });
}

export function setSentryAdminContext(adminEmail, adminRole) {
  if (!import.meta.env.VITE_SUPERADMIN_SENTRY_DSN) return;

  Sentry.setUser({ email: adminEmail || undefined });
  Sentry.setTag("admin_role", adminRole || "unknown");
  Sentry.setContext("admin", {
    email: adminEmail || "unknown",
    role: adminRole || "unknown",
  });
}

export function clearSentryContext() {
  if (!import.meta.env.VITE_SUPERADMIN_SENTRY_DSN) return;
  Sentry.setUser(null);
  Sentry.setTag("admin_role", null);
  Sentry.setContext("admin", null);
}
