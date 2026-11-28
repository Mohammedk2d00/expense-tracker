import { useCallback, useLayoutEffect, useRef, useState } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Icon, Intro, ToastProvider, type IconName } from './components/ui.tsx'
import Budgets from './pages/Budgets.tsx'
import Categories from './pages/Categories.tsx'
import Dashboard from './pages/Dashboard.tsx'
import Ledger from './pages/Ledger.tsx'

const NAV: [string, string, IconName][] = [
  ['/', 'Dashboard', 'grid'],
  ['/expenses', 'Expenses', 'list'],
  ['/income', 'Income', 'income'],
  ['/budgets', 'Budgets', 'target'],
  ['/categories', 'Categories', 'tag'],
]

export default function App() {
  const location = useLocation()
  const [introDone, setIntroDone] = useState(false)
  const finishIntro = useCallback(() => setIntroDone(true), []) // stable, so Intro's effect doesn't re-run
  const indicator = useSlidingIndicator(location.pathname)

  const links = NAV.map(([to, label, icon]) => (
    <NavLink key={to} to={to} end={to === '/'}>
      <Icon name={icon} />
      {label}
    </NavLink>
  ))
  return (
    <ToastProvider>
      <Intro onDone={finishIntro} />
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
        </header>
        {/* on phones the same links move to a bar at the bottom of the screen */}
        <nav className="bottom-nav" aria-label="Main (mobile)">{links}</nav>
        {/* a new key per page replays the entrance animation; wait for the intro so it plays where you can see it */}
        {introDone && (
          <main key={location.pathname} className="page">
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/expenses" element={<Ledger kind="expense" />} />
              <Route path="/income" element={<Ledger kind="income" />} />
              <Route path="/budgets" element={<Budgets />} />
              <Route path="/categories" element={<Categories />} />
              <Route path="/reports" element={<Navigate to="/" replace />} />
              <Route path="*" element={<h1>Page not found</h1>} />
            </Routes>
          </main>
        )}
      </div>
    </ToastProvider>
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
