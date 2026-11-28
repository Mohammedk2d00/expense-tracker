import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import Budgets from './pages/Budgets.tsx'
import Categories from './pages/Categories.tsx'
import EditExpense from './pages/EditExpense.tsx'
import Expenses from './pages/Expenses.tsx'
import Reports from './pages/Reports.tsx'

export default function App() {
  return (
    <>
      <header className="container">
        <nav>
          <ul>
            <li>
              <strong>Expense Tracker</strong>
            </li>
          </ul>
          <ul>
            <li><NavLink to="/expenses">Expenses</NavLink></li>
            <li><NavLink to="/categories">Categories</NavLink></li>
            <li><NavLink to="/budgets">Budgets</NavLink></li>
            <li><NavLink to="/reports">Reports</NavLink></li>
          </ul>
        </nav>
      </header>
      <main className="container">
        <Routes>
          <Route path="/" element={<Navigate to="/expenses" replace />} />
          <Route path="/expenses" element={<Expenses />} />
          <Route path="/expenses/:id/edit" element={<EditExpense />} />
          <Route path="/categories" element={<Categories />} />
          <Route path="/budgets" element={<Budgets />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="*" element={<h1>Page not found</h1>} />
        </Routes>
      </main>
    </>
  )
}
