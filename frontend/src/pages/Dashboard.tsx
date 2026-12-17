import { useState } from 'react'
import { Bar, Doughnut } from 'react-chartjs-2'
import { Link, useSearchParams } from 'react-router-dom'
import {
  api, categoryColor, cycleLabel, fromExpense, rateLabel, fromIncome, money, monthLabel, shiftMonth, type Currency,
  type MonthlyReport,
} from '../api.ts'
import { barAnimation, donutAnimation } from '../charts.ts'
import DueList, { dueSoon } from '../components/DueList.tsx'
import TransactionList from '../components/TransactionList.tsx'
import { Icon, Loading, Money, MonthSwitch, Progress } from '../components/ui.tsx'
import { useMe } from '../me.ts'
import { toEntry, usePending, withPending } from '../outbox.ts'
import { useLoad } from '../useLoad.ts'

const pct = (n: number) => `${Math.abs(n).toFixed(0)}%`

export default function Dashboard() {
  // no ?month= : the current month, which only the server knows (it starts on payday, not on the 1st)
  const month = useSearchParams()[0].get('month') ?? undefined
  const report = useLoad(() => api.monthlyReport(month), [month])
  const [added, setAdded] = useState(0) // bumped when a due item is added, so every card below reloads

  if (report.error) return <p role="alert" className="error">{report.error}</p>
  // the cards that don't need the report (trend, goals, due items, recent) load at the same time as it, not after it
  return <MonthView key={added} month={month} r={report.data} onChange={() => { report.reload(); setAdded((n) => n + 1) }} />
}

function MonthView({ month, r, onChange }: { month?: string; r?: MonthlyReport; onChange: () => void }) {
  const cur = useMe().main_currency
  const shown = r?.month ?? month
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <p className="muted small" style={{ margin: 0 }}>
            {r ? cycleLabel(r.start, r.end) : 'Overview'} · in {cur}{r && ` · 1 USD = ${rateLabel(r.iqd_per_usd)} IQD`}
          </p>
          <h1>{shown ? monthLabel(shown) : '…'}</h1>
        </div>
        {shown && <MonthSwitch month={shown} prev={shiftMonth(shown, -1)} next={shiftMonth(shown, 1)} to="/" />}
      </div>

      {r ? <Stats r={r} /> : <Loading lines={2} />}

      <HeadsUp month={month} />
      <DueSoon onChange={onChange} />

      <div className="grid dash">
        <section className="card span-5">
          <div className="card-head"><h2>Spending by category</h2></div>
          {r ? <SpendingDonut r={r} /> : <Loading />}
        </section>
        <section className="card span-7">
          <div className="card-head">
            <h2>Income vs spending</h2>
            <span className="muted small">Last 6 months</span>
          </div>
          <SixMonths month={month} currency={cur} />
        </section>
        <section className="card span-5">
          {r ? <BudgetsSummary r={r} /> : <><div className="card-head"><h2>Budgets</h2></div><Loading /></>}
        </section>
        <section className="card span-7">
          <div className="card-head">
            <h2>Goals</h2>
            <Link to="/goals" className="muted small">Manage</Link>
          </div>
          <GoalsSummary />
        </section>
        <section className="card" style={{ gridColumn: '1 / -1' }}>
          <div className="card-head">
            <h2>Recent transactions</h2>
            <div className="row small">
              <Link to="/expenses" className="muted">Expenses</Link>
              <Link to="/income" className="muted">Income</Link>
            </div>
          </div>
          {r ? <Recent start={r.start} end={r.end} /> : <Loading />}
        </section>
      </div>
    </div>
  )
}

function Stats({ r: saved }: { r: MonthlyReport }) {
  const r = withPending(saved, usePending()) // entries added offline count straight away
  const cur = r.currency
  const change = r.prev_total > 0 ? ((r.total - r.prev_total) / r.prev_total) * 100 : null
  const leftShare = r.income > 0 ? ((r.left - r.carried) / r.income) * 100 : null // this month only
  return (
    <div className="grid stats">
      <div className="card accent">
        <div className="spread">
          <span className="stat-label muted">Left</span>
          {leftShare !== null && <span className="chip" title="Share of income not spent or put aside">{leftShare.toFixed(0)}%</span>}
        </div>
        <div className="stat-value"><Money value={r.left} currency={cur} /></div>
        {r.carried !== 0 && (
          <div className="small muted" title="Left over from earlier months">
            {r.carried > 0 ? '+' : '−'}{money(Math.abs(r.carried), cur)} from last month
          </div>
        )}
      </div>
      <div className="card">
        <span className="stat-label">Income</span>
        <div className="stat-value"><Money value={r.income} currency={cur} /></div>
      </div>
      <div className="card">
        <div className="spread">
          <span className="stat-label">Spent</span>
          {change !== null && (
            <span className={`chip ${change > 0 ? 'bad' : 'good'}`} title="Compared with last month">
              {change > 0 ? '▲' : '▼'} {pct(change)}
            </span>
          )}
        </div>
        <div className="stat-value"><Money value={r.total} currency={cur} /></div>
      </div>
      <div className="card">
        <span className="stat-label row" style={{ gap: 6 }}><Icon name="piggy" size={16} /> Put aside</span>
        <div className="stat-value"><Money value={r.put_aside} currency={cur} /></div>
      </div>
    </div>
  )
}

function BudgetsSummary({ r }: { r: MonthlyReport }) {
  const cur = r.currency
  const budgeted = r.categories.filter((c) => c.monthly_limit !== null)
  const budgetTotal = budgeted.reduce((s, c) => s + c.monthly_limit!, 0)
  const budgetLeft = budgetTotal - budgeted.reduce((s, c) => s + c.total, 0)
  return (
    <>
      <div className="card-head">
        <h2>Budgets</h2>
        {budgeted.length > 0 ? (
          <span className={`small ${budgetLeft < 0 ? 'negative' : 'muted'}`}>
            {budgetLeft < 0 ? `${money(-budgetLeft, cur)} over` : `${money(budgetLeft, cur)} left`}
          </span>
        ) : (
          <Link to="/budgets" className="muted small">Manage</Link>
        )}
      </div>
      {budgeted.length === 0 ? (
        <p className="empty">No budgets yet. <Link to="/budgets">Set one</Link></p>
      ) : (
        <div className="stack">
          {budgeted.map((c) => (
            <div key={c.category_id}>
              <div className="spread small" style={{ marginBottom: 6 }}>
                <span className="row"><span className="dot" style={{ background: categoryColor(c.category_id) }} />{c.name}</span>
                <span className="muted">
                  <span className={c.total > c.monthly_limit! ? 'negative' : ''}>{money(c.total, cur)}</span> / {money(c.monthly_limit!, cur)}
                </span>
              </div>
              <Progress spent={c.total} limit={c.monthly_limit!} />
            </div>
          ))}
        </div>
      )}
    </>
  )
}

// spending alerts for the month shown; hidden when there is nothing to say
function HeadsUp({ month }: { month?: string }) {
  const result = useLoad(() => api.alerts(month), [month])
  if (!result.data || result.data.alerts.length === 0) return null
  const cur = result.data.currency
  return (
    <section className="card">
      <div className="card-head"><h2 className="row"><Icon name="alert" size={18} /> Heads up</h2></div>
      <div className="stack">
        {result.data.alerts.map((a) => (
          <div key={a.category_id} className={`alert ${a.kind}`}>
            <span className="dot" style={{ background: categoryColor(a.category_id) }} />
            <span>
              {a.kind === 'over' && <><strong>{a.name}</strong> is over budget: {money(a.total, cur)} of {money(a.limit!, cur)}.</>}
              {a.kind === 'pace' && <><strong>{a.name}</strong> is going fast: {money(a.total, cur)} so far, heading for{' '}
                {money(a.projected!, cur)} by the end of the month (budget {money(a.limit!, cur)}).</>}
              {a.kind === 'unusual' && <><strong>{a.name}</strong> is higher than usual: {money(a.total, cur)} so far, usually
                about {money(a.usual!, cur)} a month.</>}
            </span>
          </div>
        ))}
      </div>
    </section>
  )
}

// repeating items due within a week (or overdue); hidden when nothing is due. Adding one refreshes the month's numbers.
function DueSoon({ onChange }: { onChange: () => void }) {
  const items = useLoad(api.listRecurring)
  const due = dueSoon(items.data ?? [])
  if (items.error) return <p role="alert" className="error">{items.error}</p>
  if (due.length === 0) return null
  return (
    <section className="card">
      <div className="card-head">
        <h2>Due soon</h2>
        <Link to="/repeating" className="muted small">Manage</Link>
      </div>
      <DueList items={due} onChange={() => { items.reload(); onChange() }} />
    </section>
  )
}

function GoalsSummary() {
  const goals = useLoad(api.listGoals)
  if (goals.error) return <p role="alert" className="error">{goals.error}</p>
  if (!goals.data) return <Loading />
  if (goals.data.length === 0) return <p className="empty">No goals yet. <Link to="/goals">Set a savings goal</Link></p>
  return (
    <div className="stack">
      {goals.data.map((g) => (
        <div key={g.id}>
          <div className="spread small" style={{ marginBottom: 6 }}>
            <span className="row"><Icon name="flag" size={14} />{g.name}</span>
            <span className="muted">{money(g.saved, g.currency)} / {money(g.target, g.currency)}</span>
          </div>
          <Progress spent={g.saved} limit={g.target} goal />
        </div>
      ))}
    </div>
  )
}

function SpendingDonut({ r }: { r: MonthlyReport }) {
  const spent = r.categories.filter((c) => c.total > 0 && c.kind === 'spending')
  if (spent.length === 0) return <p className="empty">Nothing spent this month.</p>
  return (
    <>
      <div className="donut">
        <Doughnut
          data={{
            labels: spent.map((c) => c.name),
            datasets: [{
              data: spent.map((c) => c.total),
              backgroundColor: spent.map((c) => categoryColor(c.category_id)),
              borderWidth: 0, borderRadius: 8, spacing: 4,
            }],
          }}
          options={{ cutout: '74%', animation: donutAnimation, plugins: { legend: { display: false } } }}
        />
        <div className="donut-center">
          <span className="muted small">Spent</span>
          <strong><Money value={r.total} currency={r.currency} /></strong>
        </div>
      </div>
      <div className="legend small">
        {spent.map((c) => (
          <div key={c.category_id}>
            <span className="dot" style={{ background: categoryColor(c.category_id) }} />
            <span>{c.name}</span>
            <strong>{money(c.total, r.currency)}</strong>
          </div>
        ))}
      </div>
    </>
  )
}

function SixMonths({ month, currency }: { month?: string; currency: Currency }) {
  const trend = useLoad(() => api.trend(month), [month, currency]) // one request for all 6 months
  if (trend.error) return <p role="alert" className="error">{trend.error}</p>
  if (!trend.data) return <div className="bar-chart"><Loading lines={4} /></div>
  const points = trend.data.points
  return (
    <div className="bar-chart">
      <Bar
        data={{
          labels: points.map((x) => monthLabel(x.month, 'short')),
          datasets: [
            { label: 'Income', data: points.map((x) => x.income), backgroundColor: '#c6f432', borderRadius: 6 },
            { label: 'Spent', data: points.map((x) => x.spent), backgroundColor: '#3a413c', borderRadius: 6 },
          ],
        }}
        options={{
          maintainAspectRatio: false,
          animation: barAnimation,
          plugins: { legend: { position: 'bottom', labels: { usePointStyle: true, boxWidth: 8 } } },
          scales: { x: { grid: { display: false } }, y: { ticks: { callback: (v) => money(Number(v), currency).replace('.00', '') } } },
        }}
      />
    </div>
  )
}

// waits for the report: the month's first and last day depend on payday
function Recent({ start, end }: { start: string; end: string }) {
  const range = { from: start, to: end }
  const entries = useLoad(async () => {
    const [expenses, incomes] = await Promise.all([api.listExpenses({ ...range, limit: 6 }), api.listIncomes({ ...range, limit: 6 })])
    return [...expenses.map(fromExpense), ...incomes.map(fromIncome)]
      .sort((a, b) => b.date.localeCompare(a.date))
      .slice(0, 6)
  }, [start, end])
  const pending = usePending().filter((p) => p.input.date >= start && p.input.date <= end).map(toEntry)
  const shown = [...pending, ...(entries.data ?? [])].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 6)
  if (entries.error && !pending.length) return <p role="alert" className="error">{entries.error}</p>
  if (!entries.data && !pending.length) return <Loading />
  return <TransactionList entries={shown} empty="No transactions this month." />
}
