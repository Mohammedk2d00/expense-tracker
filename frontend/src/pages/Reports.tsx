import { ArcElement, BarElement, CategoryScale, Chart, Colors, Legend, LinearScale, Tooltip } from 'chart.js'
import { Bar, Doughnut } from 'react-chartjs-2'
import { Link, useSearchParams } from 'react-router-dom'
import { api, money, shiftMonth } from '../api.ts'
import { useLoad } from '../useLoad.ts'

// Chart.js only bundles the chart parts that are registered
Chart.register(ArcElement, BarElement, CategoryScale, LinearScale, Tooltip, Legend, Colors)

export default function Reports() {
  const [params] = useSearchParams()
  const month = params.get('month') ?? undefined // no month: the server picks the current one
  const report = useLoad(() => api.monthlyReport(month), [month])

  if (report.error) return <p role="alert" className="error">{report.error}</p>
  if (!report.data) return <p aria-busy="true">Loading…</p>
  const r = report.data
  const spent = r.categories.filter((c) => c.total > 0)

  return (
    <>
      <div className="month-nav">
        <Link to={`/reports?month=${r.prev_month}`}>&larr; {r.prev_month}</Link>
        <h1>{r.month}</h1>
        <Link to={`/reports?month=${r.next_month}`}>{r.next_month} &rarr;</Link>
      </div>
      <p>Total spent: <strong>{money(r.total)}</strong></p>

      {r.categories.length === 0 ? (
        <p>No expenses or budgets this month.</p>
      ) : (
        <div className="overflow-auto">
          <table className="striped">
            <thead>
              <tr><th>Category</th><th>Expenses</th><th>Spent</th><th>Limit</th><th></th></tr>
            </thead>
            <tbody>
              {r.categories.map((c) => (
                <tr key={c.name}>
                  <td>{c.name}</td>
                  <td>{c.n}</td>
                  <td>{money(c.total)}</td>
                  <td>{c.monthly_limit === null ? '-' : money(c.monthly_limit)}</td>
                  <td>
                    {c.monthly_limit !== null && c.total > c.monthly_limit && (
                      <span className="over-budget">Over budget</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="grid charts">
        <article>
          <header>By category</header>
          {spent.length ? (
            <Doughnut data={{ labels: spent.map((c) => c.name), datasets: [{ data: spent.map((c) => c.total) }] }} />
          ) : (
            <p>Nothing spent this month.</p>
          )}
        </article>
        <article>
          <header>Last 6 months</header>
          <LastSixMonths month={r.month} />
        </article>
      </div>
    </>
  )
}

function LastSixMonths({ month }: { month: string }) {
  const months = [-5, -4, -3, -2, -1, 0].map((n) => shiftMonth(month, n))
  const totals = useLoad(() => Promise.all(months.map((m) => api.monthlyReport(m).then((r) => r.total))), [month])

  if (totals.error) return <p role="alert" className="error">{totals.error}</p>
  if (!totals.data) return <p aria-busy="true">Loading…</p>
  return (
    <Bar
      data={{ labels: months, datasets: [{ label: 'Spent', data: totals.data }] }}
      options={{ plugins: { legend: { display: false } } }}
    />
  )
}
