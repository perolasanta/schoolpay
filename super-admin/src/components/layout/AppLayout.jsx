// Platform nav filtered by platform role.
// platform_admin sees: Dashboard, Schools, Subscriptions, Revenue, Team
// platform_support sees: Dashboard, Schools only

import { useCallback, useEffect, useRef, useState } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard, Building2, CreditCard,
  TrendingUp, Users, LogOut, ShieldCheck, Settings, Menu,
} from 'lucide-react'
import { useAuth } from '../../lib/auth'
import { allowedNav, roleInfo } from '../../lib/permissions'

const ALL_NAV = [
  { id: 'dashboard',     to: '/dashboard',     icon: LayoutDashboard, label: 'Dashboard' },
  { id: 'schools',       to: '/schools',       icon: Building2,       label: 'Schools' },
  { id: 'subscriptions', to: '/subscriptions', icon: CreditCard,      label: 'Subscriptions' },
  { id: 'revenue',       to: '/revenue',       icon: TrendingUp,      label: 'Revenue' },
  { id: 'settings',      to: '/settings',      icon: Settings,        label: 'Settings' },
  { id: 'team',          to: '/team',          icon: Users,           label: 'Platform Team' },
]

export default function AppLayout({ children }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [isMobile, setIsMobile] = useState(() => window.matchMedia('(max-width: 1023px)').matches)
  const [menuOpen, setMenuOpen] = useState(false)
  const hamburgerRef = useRef(null)
  const drawerRef = useRef(null)
  const mainRef = useRef(null)

  const closeMenu = useCallback((returnFocus = true) => {
    setMenuOpen(false)
    if (returnFocus) requestAnimationFrame(() => hamburgerRef.current?.focus())
  }, [])

  const handleLogout = () => { closeMenu(false); logout(); navigate('/login') }
  const allowed = allowedNav(user?.role)
  const visibleNav = ALL_NAV.filter(item => allowed.includes(item.id))
  const info = roleInfo(user?.role)

  useEffect(() => {
    const media = window.matchMedia('(max-width: 1023px)')
    const update = e => {
      setIsMobile(e.matches)
      if (!e.matches) setMenuOpen(false)
    }
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    if (!menuOpen || !isMobile) return
    const body = document.body
    const main = mainRef.current
    const oldBodyOverflow = body.style.overflow
    const oldMainOverflow = main?.style.overflowY || ''
    const oldMainPadding = main?.style.paddingRight || ''
    const computedMainPadding = main ? window.getComputedStyle(main).paddingRight : '0px'
    const scrollbarWidth = main ? main.offsetWidth - main.clientWidth : 0
    body.style.overflow = 'hidden'
    if (main) {
      main.style.overflowY = 'hidden'
      if (scrollbarWidth) main.style.paddingRight = `calc(${computedMainPadding} + ${scrollbarWidth}px)`
    }
    const focusable = drawerRef.current?.querySelectorAll('a[href], button:not([disabled])')
    focusable?.[0]?.focus()
    return () => {
      body.style.overflow = oldBodyOverflow
      if (main) {
        main.style.overflowY = oldMainOverflow
        main.style.paddingRight = oldMainPadding
      }
    }
  }, [menuOpen, isMobile])

  useEffect(() => {
    if (!menuOpen || !isMobile) return
    const handleKeyDown = event => {
      if (event.key === 'Escape') {
        event.preventDefault()
        closeMenu()
      }
      if (event.key === 'Tab') {
        const items = [...(drawerRef.current?.querySelectorAll('a[href], button:not([disabled])') || [])]
        if (!items.length) return
        const first = items[0]
        const last = items[items.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
      }
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [menuOpen, isMobile, closeMenu])

  useEffect(() => {
    if (menuOpen) closeMenu()
  // Close the drawer after navigation.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname])

  const navigation = (
    <nav className="platform-nav">
      {visibleNav.map(({ to, icon: Icon, label }) => (
        <NavLink key={to} to={to} onClick={() => closeMenu()} className={({ isActive }) => `platform-nav-link${isActive ? ' active' : ''}`}>
          <Icon size={16} />
          {label}
        </NavLink>
      ))}
    </nav>
  )

  const userSection = (
    <div className="platform-user-section">
      <div className="platform-user-copy">
        <div style={{ fontSize: 13, fontWeight: 500 }}>{user?.full_name}</div>
        <div className="platform-user-email">{user?.email}</div>
      </div>
      <button onClick={handleLogout} className="platform-logout"><LogOut size={15} /> Sign Out</button>
    </div>
  )

  return (
    <div className="platform-shell">
      {isMobile && menuOpen && <button type="button" aria-label="Close menu" className="platform-drawer-backdrop" onClick={() => closeMenu()} />}
      <aside
        ref={drawerRef}
        id="platform-navigation-drawer"
        className={`platform-sidebar${menuOpen ? ' is-open' : ''}`}
        role={isMobile && menuOpen ? 'dialog' : undefined}
        aria-modal={isMobile && menuOpen ? 'true' : undefined}
        aria-label={isMobile ? 'Platform navigation' : undefined}
        aria-hidden={isMobile && !menuOpen ? 'true' : undefined}
        inert={isMobile && !menuOpen}
      >
        <div className="platform-brand">
          <div className="platform-brand-mark">S</div>
          <div><div className="platform-brand-name">SchoolPay</div><div className="platform-brand-caption">Platform Admin</div></div>
        </div>
        <div className="platform-role"><span style={{ color: info.color, background: `${info.color}15`, borderColor: `${info.color}30` }}><ShieldCheck size={10} /> {info.label}</span></div>
        {navigation}
        {userSection}
      </aside>

      <div className="platform-main-column">
        <header className="platform-topbar">
          {isMobile && (
            <button ref={hamburgerRef} type="button" className="platform-menu-button" aria-label="Open menu" aria-expanded={menuOpen} aria-controls="platform-navigation-drawer" onClick={() => setMenuOpen(true)}>
              <Menu size={21} />
            </button>
          )}
          {isMobile && <div className="platform-mobile-brand"><span className="platform-brand-mark">S</span><span>SchoolPay <small>Platform Admin</small></span></div>}
          {!isMobile && <div className="platform-header-spacer" />}
          <div className="platform-header-user">
            <div className="platform-avatar">{user?.full_name?.[0]?.toUpperCase()}</div>
            <span>{user?.full_name}</span>
          </div>
        </header>
        <main ref={mainRef} className="platform-main-content">{children}</main>
      </div>
    </div>
  )
}
