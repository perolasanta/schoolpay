// src/components/StagingBanner.jsx
// Shows a visible warning bar when the API reports ENVIRONMENT=staging.
// Production renders nothing.

import { useEffect, useState } from 'react'

const configuredApiUrl = import.meta.env.VITE_API_URL?.replace(/\/+$/, '')
const healthUrl = configuredApiUrl
  ? `${configuredApiUrl.replace(/\/api\/v1$/, '')}/health`
  : '/health'

export default function StagingBanner() {
  const [environment, setEnvironment] = useState(null)

  useEffect(() => {
    let active = true

    fetch(healthUrl, { headers: { Accept: 'application/json' } })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data?.environment) setEnvironment(data.environment)
      })
      .catch(() => {
        // A failed health check must never break the app.
      })

    return () => {
      active = false
    }
  }, [])

  if (environment !== 'staging') return null

  return (
    <div
      role="status"
      style={{
        background: '#b91c1c',
        color: '#ffffff',
        fontSize: '12px',
        fontWeight: 700,
        letterSpacing: '0.08em',
        padding: '6px 12px',
        position: 'relative',
        textAlign: 'center',
        textTransform: 'uppercase',
        zIndex: 9999,
      }}
    >
      Staging — test environment. No real payments or messages.
    </div>
  )
}