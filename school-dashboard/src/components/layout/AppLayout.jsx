// src/components/layout/AppLayout.jsx
// Role-aware sidebar: nav items filter by the logged-in user's role.
// school_admin sees Users link. bursar/teacher/accountant do not.

import { useState, useEffect, useRef, useCallback } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard, Users, FileText, CreditCard,
  AlertCircle, Clock, LogOut, Menu, UserCog,
  ShieldCheck, Settings, Banknote, ArrowRight, BarChart2, TrendingUp, Lock,
} from 'lucide-react'
import { useAuth } from '../../lib/auth'
import { allowedNav, roleInfo } from '../../lib/permissions'
import api from '../../lib/api'



// All possible nav items — filtered by allowedNav(role)
const ALL_NAV = [
  { id: 'dashboard',  to: '/dashboard',  icon: LayoutDashboard, label: 'Dashboard' },
  

  { id: 'students',   to: '/students',   icon: Users,           label: 'Students' },
  { id: 'invoices',   to: '/invoices',   icon: FileText,        label: 'Invoices' },
  { id: 'payments',   to: '/payments',   icon: CreditCard,      label: 'Record Payment' },
  { id: 'debtors',    to: '/debtors',    icon: AlertCircle,     label: 'Debtors' },
  { id: 'approvals',  to: '/approvals',  icon: Clock,           label: 'Approvals',
    badge: true },
  { id: 'reports', to: '/reports', icon: BarChart2, label: 'Reports' },
  { id: 'daily-collection', to: '/daily-collection', icon: TrendingUp, label: 'Daily Collection' },
  { id: 'subscriptions', to: '/subscriptions', icon: CreditCard, label: 'Subscription' },
  { id: 'users',      to: '/users',      icon: UserCog,         label: 'Manage Staff',
    adminOnly: true },
  { id: 'settings',     to: '/settings',     icon: Settings,  label: 'Settings', adminOnly: true },
  { id: 'setup',         to: '/setup',         icon: Settings,  label: 'Academic Setup' },
  { id: 'fee-structure', to: '/fee-structure',  icon: Banknote,  label: 'Fee Structure' },
  { id: 'promote', to: '/promote', icon: ArrowRight, label: 'Promote Class' },
  { id: 'modules', to: '/modules', icon: FileText, label: 'Report Cards', moduleBadge: true },
  { id: 'report-cards-setup', to: '/report-cards/setup', icon: Settings, label: 'Report Cards Setup', adminOnly: true },
  { id: 'score-entry', to: '/report-cards/scores', icon: FileText, label: 'Score Entry' },
  { id: 'class-results', to: '/report-cards/results', icon: BarChart2, label: 'Class Results' },
  { id: 'report-remarks', to: '/report-cards/remarks', icon: FileText, label: 'Report Remarks' },
  { id: 'report-card-settings', to: '/report-cards/settings', icon: Settings, label: 'Report Settings', adminOnly: true },
  { id: 'grade-scale', to: '/report-cards/grades', icon: Settings, label: 'Grade Scale', adminOnly: true },

]

export default function AppLayout({ children }) {
  const { user, logout, school } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [open, setOpen] = useState(false)
  const [pendingCount, setPendingCount] = useState(0)
  const [reportCardState, setReportCardState] = useState(null)
  const menuButtonRef = useRef(null)
  const sidebarRef = useRef(null)
  const mainRef = useRef(null)
  const wasOpenRef = useRef(false)

  const closeDrawer = useCallback(() => setOpen(false), [])
  

useEffect(() => {
  if (!allowedNav(user?.role).includes('approvals')) {
    setPendingCount(0)
    return undefined
  }

  const fetchPending = () => {
    api.get('/payments/transfer/pending')
      .then(res => setPendingCount((res.data.data || []).length))
      .catch(() => {})
  }
  fetchPending()
  // Poll every 60 seconds so badge stays fresh
  const interval = setInterval(fetchPending, 60000)
  return () => clearInterval(interval)
}, [user?.role])


  useEffect(() => {
    if (!allowedNav(user?.role).includes('modules')) return undefined
    let active = true
    api.get('/modules')
      .then(res => {
        const reportCards = (res.data?.data || []).find(m => m.module_key === 'report_cards')
        if (active) setReportCardState(reportCards?.state || 'locked')
      })
      .catch(() => {})
    return () => { active = false }
  }, [user?.role])

  const handleLogout = () => { logout(); navigate('/login') }

  useEffect(() => {
    closeDrawer()
  }, [location.pathname, closeDrawer])

  useEffect(() => {
    if (sidebarRef.current) {
      sidebarRef.current.inert = !open && window.matchMedia('(max-width: 1023px)').matches
    }
  }, [open])

  useEffect(() => {
    if (!open) return undefined
    const sidebar = sidebarRef.current
    const main = mainRef.current
    const body = document.body
    const previousBodyOverflow = body.style.overflow
    const previousMainOverflow = main?.style.overflowY || ''
    const previousCompensation = main?.style.getPropertyValue('--drawer-scrollbar-compensation') || ''
    const scrollbarWidth = main ? main.offsetWidth - main.clientWidth : 0

    body.style.overflow = 'hidden'
    if (main) {
      main.style.overflowY = 'hidden'
      if (scrollbarWidth > 0) {
        main.style.setProperty('--drawer-scrollbar-compensation', `${scrollbarWidth}px`)
      }
    }

    if (sidebar) {
      sidebar.inert = false
      sidebar.querySelector('a, button')?.focus()
    }

    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        closeDrawer()
        return
      }
      if (event.key !== 'Tab' || !sidebar) return
      const focusable = [...sidebar.querySelectorAll('a[href], button:not([disabled])')]
      if (!focusable.length) return
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (!sidebar.contains(document.activeElement)) {
        event.preventDefault()
        first.focus()
        return
      }
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      body.style.overflow = previousBodyOverflow
      if (main) {
        main.style.overflowY = previousMainOverflow
        if (previousCompensation) main.style.setProperty('--drawer-scrollbar-compensation', previousCompensation)
        else main.style.removeProperty('--drawer-scrollbar-compensation')
      }
    }
  }, [open, closeDrawer])

  useEffect(() => {
    const onResize = () => {
      if (window.matchMedia('(min-width: 1024px)').matches) closeDrawer()
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [closeDrawer])

  useEffect(() => {
    if (wasOpenRef.current && !open && window.matchMedia('(max-width: 1023px)').matches) {
      requestAnimationFrame(() => menuButtonRef.current?.focus())
    }
    wasOpenRef.current = open
  }, [open])

  const allowed = allowedNav(user?.role)
  const visibleNav = ALL_NAV.filter(item => {
    if (!allowed.includes(item.id)) return false
    if (item.adminOnly && user?.role !== 'school_admin') return false
    return true
  })
  const info = roleInfo(user?.role)

  return (
    <div className="app-shell" style={{ display: 'flex', height: '100vh', overflow: 'hidden' }}>

      {/* Mobile overlay */}
      {open && (
        <div
          className="mobile-nav-backdrop"
          aria-hidden="true"
          onClick={() => closeDrawer()}
          style={{ position: 'fixed', inset: 0, zIndex: 30, background: 'rgba(0,0,0,0.6)' }}
        />
      )}

      {/* Sidebar */}
      <aside
        ref={sidebarRef}
        id="schoolpay-main-navigation"
        className={`app-sidebar${open ? ' is-open' : ''}`}
        role={open ? 'dialog' : undefined}
        aria-label={open ? 'Main navigation' : undefined}
        aria-modal={open ? 'true' : undefined}
        aria-hidden={!open && window.matchMedia('(max-width: 1023px)').matches ? 'true' : undefined}
        style={{
        width: 240,
        background: 'var(--navy-900)',
        borderRight: '1px solid var(--border)',
        display: 'flex',
        flexDirection: 'column',
        flexShrink: 0,
        zIndex: 40,
      }}>
        {/* Logo */}
        <div style={{ padding: '24px 20px 20px', borderBottom: '1px solid var(--border)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{
              width: 34, height: 34,
              background: 'linear-gradient(135deg, var(--gold-500), var(--gold-400))',
              borderRadius: 8,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontFamily: 'var(--font-display)', fontWeight: 700, fontSize: 16,
              color: 'var(--navy-950)',
            }}>S</div>
            <div>
              <div style={{ fontFamily: 'var(--font-display)', fontSize: 16, fontWeight: 600 }}>SchoolPay</div>
              <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: -2 }}>Fee Management</div>
            </div>
          </div>
        </div>

        {/* School name + role badge */}
        <div style={{ padding: '14px 20px', borderBottom: '1px solid var(--border)' }}>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 4 }}>School</div>
          <div style={{ fontSize: 13, fontWeight: 500, color: 'var(--gold-400)', lineHeight: 1.3, marginBottom: 8 }}>
            {user?.school_name || 'Loading...'}
          </div>
          {/* Role badge */}
          <div style={{
            display: 'inline-flex', alignItems: 'center', gap: 5,
            background: `${info.color}15`,
            border: `1px solid ${info.color}30`,
            color: info.color,
            borderRadius: 20, padding: '2px 8px',
            fontSize: 11, fontWeight: 500,
          }}>
            <ShieldCheck size={10} />
            {info.label}
          </div>
        </div>

        {/* Navigation */}
        <nav style={{ flex: 1, padding: '12px 10px', overflowY: 'auto' }}>
          {visibleNav.map(({ to, icon: Icon, label, badge, moduleBadge }) => (
            <NavLink
              key={to}
              to={to}
              onClick={closeDrawer}
              style={({ isActive }) => ({
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                padding: '10px 12px',
                borderRadius: 'var(--radius-sm)',
                marginBottom: 2,
                color: isActive ? 'var(--gold-400)' : 'var(--text-secondary)',
                background: isActive ? 'rgba(212,168,67,0.08)' : 'transparent',
                fontWeight: isActive ? 500 : 400,
                fontSize: 14,
                transition: 'all 0.15s',
                textDecoration: 'none',
                borderLeft: isActive ? '2px solid var(--gold-500)' : '2px solid transparent',
              })}
            >
              <Icon size={16} style={{ flexShrink: 0 }} />
              <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {label}
              </span>

              {moduleBadge && reportCardState && reportCardState !== 'active' && (
                <span
                  aria-label={reportCardState === 'locked' ? 'Locked' : 'Free trial'}
                  style={{
                    marginLeft: 'auto', flexShrink: 0,
                    display: 'inline-flex', alignItems: 'center', gap: 3,
                    background: 'rgba(245,158,11,0.12)', color: '#fbbf24',
                    border: '1px solid rgba(245,158,11,0.25)',
                    borderRadius: 10, padding: '1px 6px',
                    fontSize: 10, fontWeight: 700, lineHeight: '14px',
                  }}
                >
                  {reportCardState === 'locked' ? <Lock size={10} /> : 'TRIAL'}
                </span>
              )}

		{badge && pendingCount > 0 && (
		  <span style={{
		    marginLeft: 'auto',
		    background: 'var(--danger)',
		    color: 'white',
		    fontSize: 10, fontWeight: 700,
		    borderRadius: 10,
		    padding: pendingCount > 9 ? '1px 5px' : '1px 6px',
		    minWidth: 16,
		    textAlign: 'center',
		    lineHeight: '14px',
		    display: 'inline-block',
		    animation: 'pulse 2s infinite',
		  }}>{pendingCount > 99 ? '99+' : pendingCount}</span>
		)}            </NavLink>
          ))}
        </nav>

        {/* User + Logout */}
        <div style={{ padding: '16px 20px', borderTop: '1px solid var(--border)' }}>
          <div style={{ marginBottom: 12 }}>
            <div style={{ fontSize: 13, fontWeight: 500 }}>{user?.full_name}</div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{user?.email}</div>
          </div>
          <button
            onClick={handleLogout}
            style={{
              display: 'flex', alignItems: 'center', gap: 8,
              background: 'none', border: 'none',
              color: 'var(--text-muted)', cursor: 'pointer',
              fontSize: 13, padding: 0, transition: 'color 0.15s',
            }}
            onMouseEnter={e => e.currentTarget.style.color = 'var(--danger)'}
            onMouseLeave={e => e.currentTarget.style.color = 'var(--text-muted)'}
          >
            <LogOut size={15} /> Sign Out
          </button>
        </div>
      </aside>

      {/* Main area */}
      <div className="app-main-column" style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        {/* Topbar */}
        <header className="app-topbar" style={{
          height: 60,
          background: 'var(--navy-900)',
          borderBottom: '1px solid var(--border)',
          display: 'flex', alignItems: 'center',
          padding: '0 24px', gap: 16, flexShrink: 0,
        }}>
          <button
            ref={menuButtonRef}
            type="button"
            className="mobile-menu-button"
            aria-label={pendingCount > 0
              ? `Open menu, ${pendingCount} pending transfer approval${pendingCount === 1 ? '' : 's'}`
              : 'Open menu'}
            aria-expanded={open}
            aria-controls="schoolpay-main-navigation"
            onClick={() => setOpen(true)}
          >
            <Menu size={22} aria-hidden="true" />
            {pendingCount > 0 && (
              <span className="mobile-menu-notification" aria-hidden="true">
                {pendingCount > 99 ? '99+' : pendingCount}
              </span>
            )}
          </button>
          <div className="mobile-brand" aria-hidden="true">
            <span className="mobile-brand-mark">S</span>
            <span className="mobile-brand-copy">
              <strong>SchoolPay</strong>
              <small>{user?.school_name || school?.name || 'Fee Management'}</small>
            </span>
          </div>
          <div className="desktop-topbar-spacer" style={{ flex: 1 }} />
          <div className="desktop-user-display" style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-secondary)' }}>
            <div style={{
              width: 30, height: 30,
              background: 'linear-gradient(135deg, var(--navy-600), var(--navy-700))',
              borderRadius: '50%',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: 12, fontWeight: 600, color: 'var(--gold-400)',
              border: '1px solid var(--border-accent)',
            }}>
              {user?.full_name?.[0]?.toUpperCase()}
            </div>
            {user?.full_name}
          </div>
        </header>

{/* Demo banner — shows on every page when in demo mode */}
        {school?.mode === 'demo' && (
          <div style={{
            background: '#78350F',
            borderBottom: '1px solid #92400E',
            padding: '8px 24px',
            fontSize: 13,
            color: '#FDE68A',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
          }}>
            ⚠️ <strong>DEMO MODE</strong> — Payments are simulated with test keys.
            No real money is charged.
            {school.demo_expires_at && (
              <span style={{ marginLeft: 8, opacity: 0.8 }}>
                Trial expires: {new Date(school.demo_expires_at).toLocaleDateString('en-NG')}
              </span>
            )}
          </div>
        )}

        {/* Page content */}
        <main ref={mainRef} className={`app-main-content${open ? ' drawer-open' : ''}`} style={{ flex: 1, overflowY: 'auto', padding: '28px 32px' }}>
          {children}
        </main>
      </div>
    </div>
  )
}
