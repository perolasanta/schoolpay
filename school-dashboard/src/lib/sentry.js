// src/lib/sentry.js
//
// Sentry initialisation for SchoolPay React frontend.
// Import and call initSentry() once in main.jsx before rendering.
//
// Install:
//   npm install @sentry/react
//
// Environment variables (in .env.template and passed as build-args):
//   VITE_SENTRY_DSN=https://xxx@oXXX.ingest.sentry.io/XXXX
//   VITE_SENTRY_ENVIRONMENT=production
//   VITE_APP_VERSION=1.0.0
//
// NOTE: Use a SEPARATE Sentry project for frontend vs backend.
//   Frontend project  → JavaScript / React platform
//   Backend project   → Python platform
// This keeps errors clean and separate in your Sentry dashboard.

import * as Sentry from "@sentry/react";

export function initSentry() {
  // Silently skip if DSN not configured (local dev)
  if (!import.meta.env.VITE_SENTRY_DSN) {
    return;
  }

  Sentry.init({
    dsn: import.meta.env.VITE_SENTRY_DSN,
    environment: import.meta.env.VITE_SENTRY_ENVIRONMENT || "production",
    release: import.meta.env.VITE_APP_VERSION || "1.0.0",

    integrations: [
      // Trace React Router v6 routes automatically
      // Wraps useRoutes / BrowserRouter to create transactions per route
      Sentry.reactRouterV6BrowserTracingIntegration({
        useEffect: undefined, // will be set in main.jsx wrapper
      }),

      // Capture console.error calls as breadcrumbs
      Sentry.breadcrumbsIntegration({
        console: true,
        fetch: true,
        xhr: false,
      }),
    ],

    // 10% of page navigations are traced — free tier safe.
    // Only raise this if you need performance data on specific pages.
    tracesSampleRate: 0.1,

    // Only send errors, not every console.log
    sampleRate: 1.0,

    // Never send PII — student names, phone numbers must stay on-server
    sendDefaultPii: false,

    // Only report errors from your own domain — not browser extensions etc.
    allowUrls: [
      /https:\/\/app\.schoolpay\.com\.ng/,
      /https:\/\/pay\.schoolpay\.com\.ng/,
    ],

    // Ignore common noise that isn't actionable
    ignoreErrors: [
      "ResizeObserver loop limit exceeded",
      "ResizeObserver loop completed",
      "Network request failed",
      "Load failed",
      /ChunkLoadError/,       // happens when user has old bundle cached
      /Loading chunk \d+ failed/,
    ],

    beforeSend(event) {
      // Drop events from the public payment page that are just
      // "token not found" — expected when tokens expire
      if (event.request?.url?.includes("/pay/") &&
          event.exception?.values?.[0]?.value?.includes("token")) {
        return null;
      }
      return event;
    },
  });
}


/**
 * Set the current school context on the Sentry scope.
 * Call this after login when you have the school details from the JWT.
 *
 * Usage in your auth context / login handler:
 *   import { setSentrySchoolContext } from '../lib/sentry'
 *   setSentrySchoolContext(user.school_id, user.school_name, user.role)
 */
export function setSentrySchoolContext(schoolId, schoolName, userRole) {
  if (!import.meta.env.VITE_SENTRY_DSN) return;

  Sentry.setTag("school_id", schoolId);
  Sentry.setTag("user_role", userRole);
  Sentry.setContext("school", {
    id: schoolId,
    name: schoolName,
    role: userRole,
  });
}


/**
 * Clear school context on logout.
 * Prevents the previous school's context leaking into post-logout errors.
 */
export function clearSentryContext() {
  if (!import.meta.env.VITE_SENTRY_DSN) return;
  Sentry.setTag("school_id", null);
  Sentry.setTag("user_role", null);
  Sentry.setContext("school", null);
}
