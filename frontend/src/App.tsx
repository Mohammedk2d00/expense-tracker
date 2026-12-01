import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api, authApi, OfflineError, type Me } from './api.ts'
import { clearLoadCache, reloadAll, useLoad } from './useLoad.ts'
import { MeContext } from './me.ts'
import { flush, lastBasics, rememberBasics, setOwner, usePending } from './outbox.ts'
import { Icon, Intro, ToastProvider, useToast, type IconName } from './components/ui.tsx'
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
    // offline: open as the last person signed in here, so entries can still be added (sent once back online)
    authApi.me().then(setSignedIn, (e) => setSignedIn(e instanceof OfflineError ? lastBasics()?.me ?? null : null))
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
  const online = useOnline()
  const pending = usePending()
  const toast = useToast()
  const categories = useLoad(api.listCategories)
  useEffect(() => setOwner(me.username), [me.username])
  useEffect(() => rememberBasics(me, categories.data), [me, categories.data])
  // back online (or the app just opened): send what was added offline, then bring every page up to date.
  // While entries wait, try again every 30 s too (the phone may say "online" on Wi-Fi with no internet).
  const waiting = pending.length > 0
  const wasOffline = useRef(false)
  useEffect(() => {
    if (!online) {
      wasOffline.current = true
      return
    }
    let reconnected = wasOffline.current // pages loaded while offline need loading again, even with nothing to send
    wasOffline.current = false
    const send = () => flush((p, reason) => toast(`Couldn't add "${p.input.title}": ${reason}`)).then((sent) => {
      if (sent) toast(`Sent ${sent} ${sent === 1 ? 'entry' : 'entries'} added offline`)
      if (sent || reconnected) reloadAll()
      reconnected = false
    })
    send()
    if (!waiting) return
    const timer = setInterval(send, 30_000)
    return () => clearInterval(timer)
  }, [online, waiting, me.username, toast])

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
      {(!online || pending.length > 0) && (
        <div className="offline-bar" role="status">
          {online ? "Can't reach the server yet" : "You're offline"}
          {pending.length > 0 && ` · ${pending.length} ${pending.length === 1 ? 'entry' : 'entries'} waiting to sync`}
          {!online && ' · you can still add expenses and income'}
        </div>
      )}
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

function useOnline() {
  const [online, setOnline] = useState(navigator.onLine)
  useEffect(() => {
    const update = () => setOnline(navigator.onLine)
    window.addEventListener('online', update)
    window.addEventListener('offline', update)
    return () => {
      window.removeEventListener('online', update)
      window.removeEventListener('offline', update)
    }
  }, [])
  return online
}
