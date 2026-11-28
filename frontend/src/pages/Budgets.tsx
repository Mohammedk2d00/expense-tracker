import { useState, type FormEvent } from 'react'
import { api, type Budget } from '../api.ts'
import { useLoad } from '../useLoad.ts'

export default function Budgets() {
  const budgets = useLoad(api.listBudgets)

  return (
    <>
      <h1>Monthly budgets</h1>
      <p>Leave a limit blank to remove that category's budget.</p>
      {budgets.error && <p role="alert" className="error">{budgets.error}</p>}
      {budgets.data?.length === 0 && <p>No categories yet. Add one on the Categories page.</p>}
      {!!budgets.data?.length && (
        <table>
          <thead>
            <tr><th>Category</th><th>Monthly limit</th></tr>
          </thead>
          <tbody>
            {budgets.data.map((b) => <BudgetRow key={b.category_id} budget={b} />)}
          </tbody>
        </table>
      )}
    </>
  )
}

// each row keeps its own input and save state, so editing one row never disturbs another
function BudgetRow({ budget }: { budget: Budget }) {
  const [limit, setLimit] = useState(budget.monthly_limit?.toString() ?? '')
  const [status, setStatus] = useState<string>()
  const [error, setError] = useState<string>()

  async function save(e: FormEvent) {
    e.preventDefault()
    setStatus(undefined)
    setError(undefined)
    try {
      await api.setBudget(budget.category_id, limit === '' ? null : Number(limit))
      setStatus('Saved')
    } catch (err) {
      setError((err as Error).message)
    }
  }

  return (
    <tr>
      <td>{budget.name}</td>
      <td>
        <form onSubmit={save}>
          <fieldset role="group">
            <input aria-label={`Monthly limit for ${budget.name}`} type="number" step="0.01" min="0.01"
                   placeholder="No budget" value={limit} onChange={(e) => setLimit(e.target.value)} />
            <button>Save</button>
          </fieldset>
          {status && <small>{status}</small>}
          {error && <small role="alert" className="error">{error}</small>}
        </form>
      </td>
    </tr>
  )
}
