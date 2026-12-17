import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import {
  api, categoryColor, CURRENCIES, cycleLabel, money, monthLabel, type Budget, type CategoryKind, type CategoryTotal, type Currency, type Plan,
} from '../api.ts'
import { Loading, Money, Progress, Segmented, useToast } from '../components/ui.tsx'
import { useLoad } from '../useLoad.ts'

export default function Budgets() {
  const budgets = useLoad(api.listBudgets)
  const report = useLoad(() => api.monthlyReport()) // this month's spending per category
  const categories = useLoad(api.listCategories)
  const plan = useLoad(api.getPlan)
  const kindOf = new Map(categories.data?.map((c) => [c.id, c.kind]))

  const error = budgets.error ?? report.error ?? plan.error
  if (error) return <p role="alert" className="error">{error}</p>
  if (!budgets.data || !report.data || !plan.data) return <Loading />
  const spentBy = new Map(report.data.categories.map((c) => [c.category_id, c]))

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <p className="muted small" style={{ margin: 0 }}>
            {monthLabel(report.data.month)} · {cycleLabel(report.data.start, report.data.end)}
          </p>
          <h1>Budgets</h1>
        </div>
      </div>
      <PlanCard plan={plan.data} onSaved={plan.reload} />
      {budgets.data.length === 0 && <p className="card">No categories yet. Add one on the Categories page.</p>}
      <div className="grid cards">
        {budgets.data.map((b) => (
          <BudgetCard key={b.category_id} budget={{ ...b, kind: kindOf.get(b.category_id) }} spent={spentBy.get(b.category_id)}
                      main={report.data!.currency} onSaved={() => { budgets.reload(); report.reload(); plan.reload() }} />
        ))}
      </div>
    </div>
  )
}

// The monthly plan ("give every dinar a job"): the income you expect, minus everything given to budgets, = left to
// assign. Expected income is the total of the repeating income items unless you type your own.
function PlanCard({ plan: p, onSaved }: { plan: Plan; onSaved: () => void }) {
  const cur = p.currency
  const [editing, setEditing] = useState(false)
  const [amount, setAmount] = useState('')
  const [currency, setCurrency] = useState<Currency>(cur)
  const [error, setError] = useState<string>()
  const toast = useToast()

  async function save(value: number | null) {
    setError(undefined)
    try {
      await api.setExpectedIncome(value, currency)
      toast(value === null ? 'Using your repeating income' : 'Expected income saved')
      setEditing(false)
      onSaved()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  return (
    <section className="card stack">
      <div className="spread">
        <h2>Monthly plan</h2>
        {p.expected_income > 0 && p.left_to_assign === 0 && <span className="chip good">Everything has a job</span>}
        {p.left_to_assign < 0 && <span className="chip bad">Over-assigned</span>}
      </div>
      <div className="plan-stats">
        <div>
          <span className="stat-label muted">Expected income</span>
          <div className="stat-value"><Money value={p.expected_income} currency={cur} /></div>
        </div>
        <div>
          <span className="stat-label muted">Assigned to budgets</span>
          <div className="stat-value"><Money value={p.assigned} currency={cur} /></div>
        </div>
        <div>
          <span className="stat-label muted">Left to assign</span>
          <div className={`stat-value ${p.left_to_assign < 0 ? 'negative' : 'positive'}`}><Money value={p.left_to_assign} currency={cur} /></div>
        </div>
      </div>
      {p.expected_income > 0 && <Progress spent={p.assigned} limit={p.expected_income} />}
      {editing ? (
        <form className="row" onSubmit={(e: FormEvent) => { e.preventDefault(); save(Number(amount)) }}>
          <input className="input" type="number" step={currency === 'IQD' ? 1 : 0.01} min={0} required autoFocus
                 placeholder="Income you expect each month" aria-label="Expected monthly income" value={amount}
                 onChange={(e) => setAmount(e.target.value)} />
          <Segmented label="Currency of the expected income" value={currency} options={CURRENCIES} onChange={setCurrency} />
          <button className="btn btn-primary">Save</button>
          <button type="button" className="btn" onClick={() => setEditing(false)}>Cancel</button>
        </form>
      ) : (
        <div className="spread small">
          <span className="muted">
            {p.expected_source === 'typed'
              ? `Typed in by you · repeating income: ${money(p.repeating_income, cur)}`
              : p.repeating_income > 0
                ? <>From your <Link to="/repeating">repeating income</Link></>
                : <>Add your salary on the <Link to="/repeating">Repeating</Link> page, or type what you expect.</>}
          </span>
          <span className="row">
            {p.expected_source === 'typed' && <button className="btn btn-sm" onClick={() => save(null)}>Use repeating income</button>}
            <button className="btn btn-sm" onClick={() => { setAmount(String(p.expected_income || '')); setCurrency(cur); setEditing(true) }}>
              Change
            </button>
          </span>
        </div>
      )}
      {error && <p role="alert" className="error small">{error}</p>}
    </section>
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

  async function save(e?: FormEvent, rollover?: boolean) {
    e?.preventDefault()
    setStatus(undefined)
    try {
      const result = await api.setBudget(budget.category_id, limit === '' ? null : Number(limit), currency, rollover)
      toast(result.monthly_limit === null ? `${budget.name} budget removed`
        : rollover === undefined ? `${budget.name} budget saved`
          : `${budget.name}: unspent money ${rollover ? 'now rolls over' : 'no longer rolls over'}`)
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
          {spent && spent.rolled_over > 0 && ` · includes ${money(spent.rolled_over, main)} rolled over`}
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
      {budget.monthly_limit !== null && (
        <label className="row small muted">
          <input type="checkbox" checked={budget.rollover} onChange={(e) => save(undefined, e.target.checked)} />
          Roll over unspent money to next month
        </label>
      )}
      {status && <span role="alert" className="error small">{status}</span>}
    </section>
  )
}
