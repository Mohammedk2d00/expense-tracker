import { Link, NavLink, Navigate, Route, Routes } from 'react-router-dom'
import { Icon, type IconName } from './components/ui.tsx'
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
  const links = NAV.map(([to, label, icon]) => (
    <NavLink key={to} to={to} end={to === '/'}>
      <Icon name={icon} />
      {label}
    </NavLink>
  ))
  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand-mark"><Icon name="wallet" /></span>
          Expense Tracker
        </Link>
        <nav className="tabs" aria-label="Main">{links}</nav>
      </header>
      {/* on phones the same links move to a bar at the bottom of the screen */}
      <nav className="bottom-nav" aria-label="Main (mobile)">{links}</nav>
      <main>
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
    </div>
  )
}
