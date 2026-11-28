import { useState, type FormEvent } from 'react'
import { api, categoryColor, money, monthLabel, type Budget, type CategoryTotal } from '../api.ts'
import { Loading, Money, Progress, useToast } from '../components/ui.tsx'
import { useLoad } from '../useLoad.ts'

export default function Budgets() {
  const budgets = useLoad(api.listBudgets)
  const report = useLoad(() => api.monthlyReport()) // this month's spending per category

  const error = budgets.error ?? report.error
  if (error) return <p role="alert" className="error">{error}</p>
  if (!budgets.data || !report.data) return <Loading />
  const spentBy = new Map(report.data.categories.map((c) => [c.category_id, c]))

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <p className="muted small" style={{ margin: 0 }}>{monthLabel(report.data.month)}</p>
          <h1>Budgets</h1>
        </div>
      </div>
      {budgets.data.length === 0 && <p className="card">No categories yet. Add one on the Categories page.</p>}
      <div className="grid cards">
        {budgets.data.map((b) => (
          <BudgetCard key={b.category_id} budget={b} spent={spentBy.get(b.category_id)} onSaved={report.reload} />
        ))}
      </div>
    </div>
  )
}

// each card keeps its own input and save state, so editing one never disturbs another
function BudgetCard({ budget, spent, onSaved }: { budget: Budget; spent?: CategoryTotal; onSaved: () => void }) {
  const [limit, setLimit] = useState(budget.monthly_limit?.toString() ?? '')
  const [saved, setSaved] = useState(budget.monthly_limit)
  const [status, setStatus] = useState<string>()
  const toast = useToast()
  const total = spent?.total ?? 0

  async function save(e: FormEvent) {
    e.preventDefault()
    setStatus(undefined)
    try {
      const result = await api.setBudget(budget.category_id, limit === '' ? null : Number(limit))
      setSaved(result.monthly_limit)
      toast(result.monthly_limit === null ? `${budget.name} budget removed` : `${budget.name} budget saved`)
      onSaved()
    } catch (err) {
      setStatus((err as Error).message)
    }
  }

  return (
    <section className="card stack">
      <div className="spread">
        <h2 className="row"><span className="dot" style={{ background: categoryColor(budget.category_id) }} />{budget.name}</h2>
        {saved !== null && total > saved && <span className="chip bad">Over budget</span>}
      </div>
      <div>
        <div className="stat-value" style={{ marginTop: 0 }}><Money value={total} /></div>
        <span className="muted small">
          {saved === null ? 'spent this month · no budget' : (
            total > saved ? `${money(total - saved)} over ${money(saved)}` : `${money(saved - total)} left of ${money(saved)}`
          )}
        </span>
      </div>
      {saved !== null && <Progress spent={total} limit={saved} />}
      <form className="row" onSubmit={save}>
        <input className="input" type="number" step="0.01" min="0.01" placeholder="Monthly limit"
               aria-label={`Monthly limit for ${budget.name}`} value={limit} onChange={(e) => setLimit(e.target.value)} />
        <button className="btn">Save</button>
      </form>
      {status && <span role="alert" className="error small">{status}</span>}
    </section>
  )
}
