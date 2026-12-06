// src/components/ui/index.jsx
// All reusable UI primitives in one file.
// Import what you need: import { Button, Input, Modal } from '../components/ui'

import { useEffect } from 'react'
import { X } from 'lucide-react'
import clsx from 'clsx'

// ── Button ────────────────────────────────────────────────────
// Styles are applied inline so every variant is visible even though the
// utility-style class names are not defined in the global stylesheet.
export function Button({ children, variant = 'primary', size = 'md', loading, className, style, ...props }) {
  const variantStyles = {
    primary: { background: 'var(--gold-500)', color: 'var(--navy-950)', fontWeight: 600 },
    secondary: { background: 'var(--navy-800)', color: 'var(--slate-200)', border: '1px solid var(--border)' },
    danger: { background: 'rgba(239,68,68,0.15)', color: '#f87171', border: '1px solid rgba(239,68,68,0.25)' },
    ghost: { background: 'transparent', color: 'var(--slate-400)' },
    success: { background: 'rgba(34,197,94,0.15)', color: '#4ade80', border: '1px solid rgba(34,197,94,0.25)' },
  }
  const sizeStyles = {
    sm: { padding: '6px 12px', fontSize: 12 },
    md: { padding: '10px 16px', fontSize: 14 },
    lg: { padding: '12px 24px', fontSize: 16 },
  }
  const baseStyle = {
    display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 8,
    fontFamily: 'var(--font-body)', fontWeight: 500, borderRadius: 'var(--radius-sm)',
    cursor: 'pointer', border: '1px solid transparent', outline: 'none',
    transition: 'filter 0.15s, transform 0.15s', whiteSpace: 'nowrap',
    ...sizeStyles[size], ...(variantStyles[variant] || variantStyles.primary),
    ...(loading ? { opacity: 0.6, pointerEvents: 'none' } : {}),
    ...style,
  }
  return (
    <button
      className={clsx('ds-button', className)}
      style={baseStyle}
      onMouseEnter={e => { e.currentTarget.style.filter = 'brightness(1.12)' }}
      onMouseLeave={e => { e.currentTarget.style.filter = '' }}
      disabled={loading || props.disabled}
      {...props}
    >
      {loading && <Spinner size={14} />}
      {children}
    </button>
  )
}

// ── Input ─────────────────────────────────────────────────────
export function Input({ label, error, className, ...props }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {label && (
        <label style={{ fontSize: 12, fontWeight: 500, color: 'var(--text-secondary)', letterSpacing: '0.04em', textTransform: 'uppercase' }}>
          {label}
        </label>
      )}
      <input
        style={{
          background: 'var(--navy-800)',
          border: `1px solid ${error ? 'var(--danger)' : 'rgba(255,255,255,0.1)'}`,
          borderRadius: 'var(--radius-sm)',
          padding: '10px 14px',
          color: 'var(--text-primary)',
          outline: 'none',
          transition: 'border-color 0.15s',
          width: '100%',
        }}
        onFocus={e => e.target.style.borderColor = 'var(--gold-500)'}
        onBlur={e => e.target.style.borderColor = error ? 'var(--danger)' : 'rgba(255,255,255,0.1)'}
        className={className}
        {...props}
      />
      {error && <span style={{ fontSize: 12, color: 'var(--danger)' }}>{error}</span>}
    </div>
  )
}

// ── Select ────────────────────────────────────────────────────
export function Select({ label, error, children, className, ...props }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {label && (
        <label style={{ fontSize: 12, fontWeight: 500, color: 'var(--text-secondary)', letterSpacing: '0.04em', textTransform: 'uppercase' }}>
          {label}
        </label>
      )}
      <select
        style={{
          background: 'var(--navy-800)',
          border: `1px solid ${error ? 'var(--danger)' : 'rgba(255,255,255,0.1)'}`,
          borderRadius: 'var(--radius-sm)',
          padding: '10px 14px',
          color: 'var(--text-primary)',
          outline: 'none',
          width: '100%',
          cursor: 'pointer',
        }}
        className={className}
        {...props}
      >
        {children}
      </select>
      {error && <span style={{ fontSize: 12, color: 'var(--danger)' }}>{error}</span>}
    </div>
  )
}

// ── Spinner ───────────────────────────────────────────────────
export function Spinner({ size = 20, color = 'var(--gold-500)' }) {
  return (
    <svg className="spinner" width={size} height={size} viewBox="0 0 24 24" fill="none">
      <circle cx="12" cy="12" r="10" stroke="rgba(255,255,255,0.1)" strokeWidth="3" />
      <path d="M12 2a10 10 0 0 1 10 10" stroke={color} strokeWidth="3" strokeLinecap="round" />
    </svg>
  )
}

// ── Skeleton ─────────────────────────────────────────────────
export function Skeleton({ width = '100%', height = 12, radius = 'var(--radius-sm)', style }) {
  return (
    <div
      className="skeleton"
      style={{ width, height, borderRadius: radius, ...style }}
    />
  )
}

export function PageHeaderSkeleton() {
  return (
    <div style={{ marginBottom: 28 }}>
      <Skeleton width={220} height={22} style={{ marginBottom: 8 }} />
      <Skeleton width={320} height={12} />
    </div>
  )
}

export function TableSkeleton({ columns = 6, rows = 8 }) {
  const cols = Array.from({ length: columns })
  const rs = Array.from({ length: rows })
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {cols.map((_, i) => (
              <th key={`h-${i}`}>
                <Skeleton width={`${60 + (i % 3) * 12}%`} height={10} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rs.map((_, r) => (
            <tr key={`r-${r}`}>
              {cols.map((__, c) => (
                <td key={`c-${r}-${c}`}>
                  <Skeleton width={`${70 + (c % 4) * 8}%`} height={12} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function CardGridSkeleton({ cards = 4 }) {
  const items = Array.from({ length: cards })
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16 }}>
      {items.map((_, i) => (
        <div key={`card-${i}`} className="card">
          <Skeleton width={120} height={10} style={{ marginBottom: 12 }} />
          <Skeleton width={160} height={22} style={{ marginBottom: 8 }} />
          <Skeleton width={90} height={10} />
        </div>
      ))}
    </div>
  )
}

// ── Modal ─────────────────────────────────────────────────────
// Overlay is fixed to the viewport. Only the body scrolls; the header and
// an optional footer (action buttons) stay visible. Set dismissible={false}
// for destructive confirmations so Escape/overlay cannot dismiss them.
export function Modal({ title, children, footer, onClose, width = 480, dismissible = true }) {
  useEffect(() => {
    if (!dismissible) return undefined
    const handleKey = (e) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', handleKey)
    return () => document.removeEventListener('keydown', handleKey)
  }, [onClose, dismissible])

  useEffect(() => {
    const body = document.body
    const main = document.querySelector('.app-main-content')
    const previousBodyOverflow = body.style.overflow
    const previousMainOverflow = main?.style.overflowY || ''
    const previousCompensation = main?.style.getPropertyValue('--drawer-scrollbar-compensation') || ''
    const scrollbarWidth = main ? main.offsetWidth - main.clientWidth : 0
    body.style.overflow = 'hidden'
    if (main) {
      main.style.overflowY = 'hidden'
      if (scrollbarWidth > 0) main.style.setProperty('--drawer-scrollbar-compensation', `${scrollbarWidth}px`)
    }
    return () => {
      document.removeEventListener('keydown', handleKey)
      body.style.overflow = previousBodyOverflow
      if (main) {
        main.style.overflowY = previousMainOverflow
        if (previousCompensation) main.style.setProperty('--drawer-scrollbar-compensation', previousCompensation)
        else main.style.removeProperty('--drawer-scrollbar-compensation')
      }
    }
  }, [])

  return (
    <div
      className="responsive-modal-backdrop"
      onClick={dismissible ? onClose : undefined}
      style={{
        position: 'fixed', inset: 0, zIndex: 50,
        background: 'rgba(8,14,26,0.85)',
        backdropFilter: 'blur(4px)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        padding: 16, overflow: 'hidden',
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        className="animate-in responsive-modal"
        style={{
          background: 'var(--navy-900)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius-lg)',
          width: '100%', maxWidth: width,
          boxShadow: 'var(--shadow-lg)',
          display: 'flex', flexDirection: 'column',
          maxHeight: '90vh', maxHeight: '90dvh',
          overflow: 'hidden', minHeight: 0,
        }}
      >
        <div className="responsive-modal-header" style={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '20px 24px',
          borderBottom: '1px solid var(--border)',
          flexShrink: 0,
        }}>
          <h3 style={{ fontFamily: 'var(--font-display)', fontSize: 18, margin: 0 }}>{title}</h3>
          {dismissible && (
            <button className="responsive-modal-close" aria-label="Close dialog" onClick={onClose} style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', padding: 4, borderRadius: 4 }}>
              <X size={18} />
            </button>
          )}
        </div>
        <div className="responsive-modal-body" style={{ padding: 24, overflowY: 'auto', overflowX: 'hidden', flex: 1, minHeight: 0 }}>{children}</div>
        {footer && (
          <div className="responsive-modal-footer" style={{
            display: 'flex', alignItems: 'center', justifyContent: 'flex-end',
            gap: 8, flexWrap: 'wrap', padding: '16px 24px',
            borderTop: '1px solid var(--border)', flexShrink: 0,
          }}>
            {footer}
          </div>
        )}
      </div>
    </div>
  )
}

// ── EmptyState ────────────────────────────────────────────────
export function EmptyState({ icon, title, description }) {
  return (
    <div style={{ textAlign: 'center', padding: '48px 24px', color: 'var(--text-muted)' }}>
      <div style={{ fontSize: 40, marginBottom: 16, opacity: 0.4 }}>{icon}</div>
      <p style={{ fontFamily: 'var(--font-display)', fontSize: 16, color: 'var(--text-secondary)', marginBottom: 8 }}>{title}</p>
      {description && <p style={{ fontSize: 13 }}>{description}</p>}
    </div>
  )
}

// ── PageHeader ────────────────────────────────────────────────
export function PageHeader({ title, subtitle, action }) {
  return (
    <div className="page-header" style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', marginBottom: 28, gap: 16 }}>
      <div>
        <h1 style={{ fontSize: 26, fontFamily: 'var(--font-display)', marginBottom: 4 }}>{title}</h1>
        {subtitle && <p style={{ color: 'var(--text-secondary)', fontSize: 14 }}>{subtitle}</p>}
      </div>
      {action && <div style={{ flexShrink: 0 }}>{action}</div>}
    </div>
  )
}

// ── StatCard ──────────────────────────────────────────────────
export function StatCard({ label, value, sub, icon: Icon, color = 'var(--gold-500)', trend }) {
  return (
    <div className="card animate-in" style={{ display: 'flex', flexDirection: 'column', gap: 16, position: 'relative', overflow: 'hidden' }}>
      <div style={{
        position: 'absolute', top: -20, right: -20,
        width: 100, height: 100,
        background: `radial-gradient(circle, ${color}18, transparent 70%)`,
        borderRadius: '50%',
      }} />
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <span style={{ fontSize: 12, fontWeight: 500, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em' }}>{label}</span>
        {Icon && <div style={{ color, opacity: 0.7 }}><Icon size={18} /></div>}
      </div>
      <div>
        <div style={{ fontSize: 26, fontFamily: 'var(--font-display)', color: 'var(--text-primary)', lineHeight: 1 }}>{value}</div>
        {sub && <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 6 }}>{sub}</div>}
      </div>
      {trend && (
        <div style={{ fontSize: 12, color: trend > 0 ? 'var(--success)' : 'var(--danger)' }}>
          {trend > 0 ? '↑' : '↓'} {Math.abs(trend)}% from last term
        </div>
      )}
    </div>
  )
}
