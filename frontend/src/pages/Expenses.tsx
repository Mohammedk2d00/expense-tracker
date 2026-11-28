import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, money, type ExpenseFilters } from '../api.ts'
import ExpenseForm from '../ExpenseForm.tsx'
import { useLoad } from '../useLoad.ts'

const FILTER_KEYS = ['category', 'from', 'to', 'q'] as const

export default function Expenses() {
  // filters live in the URL (/expenses?category=1&q=pizza), so a filtered view can be bookmarked or refreshed
  const [params, setParams] = useSearchParams()
  const filters: ExpenseFilters = Object.fromEntries(FILTER_KEYS.map((k) => [k, params.get(k) ?? '']))
  const expenses = useLoad(() => api.listExpenses(filters), [params.toString()])
  const categories = useLoad(api.listCategories)
  const [deleteError, setDeleteError] = useState<string>()

  function setFilter(key: (typeof FILTER_KEYS)[number], value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  async function remove(id: number) {
    setDeleteError(undefined)
    try {
      await api.deleteExpense(id)
      expenses.reload()
    } catch (e) {
      setDeleteError((e as Error).message)
    }
  }

  const rows = expenses.data ?? []
  const total = rows.reduce((sum, e) => sum + e.price, 0)

  return (
    <>
      <h1>Expenses</h1>

      <section>
        <h2>Add expense</h2>
        {categories.data?.length === 0 ? (
          <p>
            <Link to="/categories">Add a category</Link> first.
          </p>
        ) : (
          <ExpenseForm
            categories={categories.data ?? []}
            submitLabel="Add"
            onSubmit={async (input) => {
              await api.createExpense(input)
              expenses.reload()
            }}
          />
        )}
      </section>

      <section>
        <h2>History</h2>
        <div className="grid">
          <select aria-label="Filter by category" value={filters.category}
                  onChange={(e) => setFilter('category', e.target.value)}>
            <option value="">All categories</option>
            {categories.data?.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
          <input aria-label="From date" type="date" value={filters.from} onChange={(e) => setFilter('from', e.target.value)} />
          <input aria-label="To date" type="date" value={filters.to} onChange={(e) => setFilter('to', e.target.value)} />
          <input aria-label="Search title" type="search" placeholder="Search title" value={filters.q}
                 onChange={(e) => setFilter('q', e.target.value)} />
        </div>

        {(expenses.error || deleteError) && <p role="alert" className="error">{expenses.error ?? deleteError}</p>}
        {expenses.data === undefined && !expenses.error ? (
          <p aria-busy="true">Loading…</p>
        ) : rows.length === 0 ? (
          <p>No expenses{params.size ? ' match these filters' : ' yet'}.</p>
        ) : (
          <div className="overflow-auto">
            <table className="striped">
              <thead>
                <tr><th>Date</th><th>Title</th><th>Category</th><th>Price</th><th></th></tr>
              </thead>
              <tbody>
                {rows.map((e) => (
                  <tr key={e.id}>
                    <td>{e.spent_on}</td>
                    <td>{e.title}</td>
                    <td>{e.category}</td>
                    <td>{money(e.price)}</td>
                    <td>
                      <div className="actions">
                        <Link role="button" className="secondary outline" to={`/expenses/${e.id}/edit`}>Edit</Link>
                        <button className="secondary outline" onClick={() => remove(e.id)}>Delete</button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr><th colSpan={3}>Total</th><th>{money(total)}</th><th></th></tr>
              </tfoot>
            </table>
          </div>
        )}
      </section>
    </>
  )
}
