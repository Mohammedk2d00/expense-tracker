import { useState, type FormEvent } from 'react'
import { api, categoryColor, CURRENCIES, money, monthLabel, type Budget, type CategoryKind, type CategoryTotal, type Currency } from '../api.ts'
import { Loading, Money, Progress, Segmented, useToast } from '../components/ui.tsx'
import { useLoad } from '../useLoad.ts'

export default function Budgets() {
  const budgets = useLoad(api.listBudgets)
  const report = useLoad(() => api.monthlyReport()) // this month's spending per category
  const categories = useLoad(api.listCategories)
  const kindOf = new Map(categories.data?.map((c) => [c.id, c.kind]))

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
          <BudgetCard key={b.category_id} budget={{ ...b, kind: kindOf.get(b.category_id) }} spent={spentBy.get(b.category_id)}
                      main={report.data!.currency} onSaved={report.reload} />
        ))}
      </div>
    </div>
  )
}

// each card keeps its own input and save state, so editing one never disturbs another.
// The limit can be set in USD or IQD; spending and the limit are shown in the person's main currency.
function BudgetCard({ budget, spent, main, onSaved }: {
  budget: Budget & { kind?: CategoryKind }
  spent?: CategoryTotal
  main: Currency
  onSaved: () => void
}) {
  const [limit, setLimit] = useState(budget.monthly_limit?.toString() ?? '')
  const [currency, setCurrency] = useState<Currency>(budget.currency ?? main)
  const [status, setStatus] = useState<string>()
  const toast = useToast()
  const total = spent?.total ?? 0
  const cap = spent?.monthly_limit ?? null // already converted to the main currency by the server

  async function save(e: FormEvent) {
    e.preventDefault()
    setStatus(undefined)
    try {
      const result = await api.setBudget(budget.category_id, limit === '' ? null : Number(limit), currency)
      toast(result.monthly_limit === null ? `${budget.name} budget removed` : `${budget.name} budget saved`)
      onSaved()
    } catch (err) {
      setStatus((err as Error).message)
    }
  }

  return (
    <section className="card stack">
      <div className="spread">
        <h2 className="row">
          <span className="dot" style={{ background: categoryColor(budget.category_id) }} />{budget.name}
          {budget.kind === 'savings' && <span className="chip">savings</span>}
        </h2>
        {cap !== null && total > cap && <span className="chip bad">Over budget</span>}
      </div>
      <div>
        <div className="stat-value" style={{ marginTop: 0 }}><Money value={total} currency={main} /></div>
        <span className="muted small">
          {cap === null ? `${budget.kind === 'savings' ? 'put aside' : 'spent'} this month · no budget` : (
            total > cap ? `${money(total - cap, main)} over ${money(cap, main)}` : `${money(cap - total, main)} left of ${money(cap, main)}`
          )}
        </span>
      </div>
      {cap !== null && <Progress spent={total} limit={cap} />}
      <form className="row" onSubmit={save}>
        <input className="input" type="number" step={currency === 'IQD' ? 1 : 0.01} min={currency === 'IQD' ? 1 : 0.01}
               placeholder="Monthly limit" aria-label={`Monthly limit for ${budget.name}`} value={limit}
               onChange={(e) => setLimit(e.target.value)} />
        <Segmented label={`Currency of the ${budget.name} limit`} value={currency} options={CURRENCIES} onChange={setCurrency} />
        <button className="btn">Save</button>
      </form>
      {status && <span role="alert" className="error small">{status}</span>}
    </section>
  )
}
