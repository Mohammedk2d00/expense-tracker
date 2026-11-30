import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { authApi, type Me } from './api.ts'
import { clearLoadCache } from './useLoad.ts'
import { MeContext } from './me.ts'
import { Icon, Intro, ToastProvider, type IconName } from './components/ui.tsx'
import Budgets from './pages/Budgets.tsx'
import Categories from './pages/Categories.tsx'
import Dashboard from './pages/Dashboard.tsx'
import Goals from './pages/Goals.tsx'
import Ledger from './pages/Ledger.tsx'
import Login from './pages/Login.tsx'
import Repeating from './pages/Repeating.tsx'
import Settings from './pages/Settings.tsx'

const NAV: [string, string, IconName][] = [
  ['/', 'Dashboard', 'grid'],
  ['/expenses', 'Expenses', 'list'],
  ['/income', 'Income', 'income'],
  ['/budgets', 'Budgets', 'target'],
  ['/goals', 'Goals', 'flag'],
  ['/repeating', 'Repeating', 'repeat'],
  ['/categories', 'Categories', 'tag'],
]

export default function App() {
  const [introDone, setIntroDone] = useState(false)
  const finishIntro = useCallback(() => setIntroDone(true), []) // stable, so Intro's effect doesn't re-run
  // undefined = still asking the server, null = signed out, otherwise the signed-in person
  const [user, setSignedIn] = useState<Me | null>()
  // a different person (or nobody) from now on: forget every cached answer before anything renders with it
  const setUser = useCallback((me: Me | null) => {
    if (me?.username !== user?.username) clearLoadCache()
    setSignedIn(me)
  }, [user?.username])

  useEffect(() => {
    authApi.me().then(setSignedIn, () => setSignedIn(null))
  }, [])
  useEffect(() => {
    const expired = () => setUser(null) // any API call answered 401: the session is over
    window.addEventListener('auth:expired', expired)
    return () => window.removeEventListener('auth:expired', expired)
  }, [setUser])

  return (
    <ToastProvider>
      <Intro onDone={finishIntro} />
      {introDone && user === null && <Login onSignedIn={setUser} />}
      {introDone && user && (
        <MeContext.Provider value={user}>
          <Shell me={user} onChange={setUser} onSignedOut={() => setUser(null)} />
        </MeContext.Provider>
      )}
    </ToastProvider>
  )
}

// The signed-in app: header, navigation and pages.
function Shell({ me, onChange, onSignedOut }: { me: Me; onChange: (me: Me) => void; onSignedOut: () => void }) {
  const location = useLocation()
  const indicator = useSlidingIndicator(location.pathname)

  const links = NAV.map(([to, label, icon]) => (
    <NavLink key={to} to={to} end={to === '/'} title={label}>
      <Icon name={icon} />
      <span className="nav-label">{label}</span>
    </NavLink>
  ))
  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand-mark"><Icon name="wallet" /></span>
          Expense Tracker
        </Link>
        <nav className="tabs" aria-label="Main" ref={indicator.navRef}>
          {indicator.style && <span className="tab-indicator" style={indicator.style} />}
          {links}
        </nav>
        <NavLink to="/settings" className="icon-btn account-btn" aria-label={`Settings (signed in as ${me.username})`}>
          <Icon name="user" />
        </NavLink>
      </header>
      {/* on phones the same links move to a bar at the bottom of the screen */}
      <nav className="bottom-nav" aria-label="Main (mobile)">{links}</nav>
      {/* a new key per page replays the entrance animation */}
      <main key={location.pathname} className="page">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/expenses" element={<Ledger kind="expense" />} />
          <Route path="/income" element={<Ledger kind="income" />} />
          <Route path="/budgets" element={<Budgets />} />
          <Route path="/goals" element={<Goals />} />
          <Route path="/repeating" element={<Repeating />} />
          <Route path="/categories" element={<Categories />} />
          <Route path="/settings" element={<Settings me={me} onChange={onChange} onSignedOut={onSignedOut} />} />
          <Route path="/reports" element={<Navigate to="/" replace />} />
          <Route path="*" element={<h1>Page not found</h1>} />
        </Routes>
      </main>
    </div>
  )
}

// The lime pill behind the active tab slides to the new tab instead of jumping.
function useSlidingIndicator(path: string) {
  const navRef = useRef<HTMLElement>(null)
  const [style, setStyle] = useState<{ transform: string; width: number }>()
  useLayoutEffect(() => {
    const measure = () => {
      const active = navRef.current?.querySelector<HTMLElement>('a.active')
      setStyle(active ? { transform: `translateX(${active.offsetLeft}px)`, width: active.offsetWidth } : undefined)
    }
    measure()
    document.fonts?.ready.then(measure) // widths change once the font has loaded
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [path])
  return { navRef, style }
}
