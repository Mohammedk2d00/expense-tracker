import { useState, type FormEvent } from 'react'
import { api, CURRENCIES, categoryColor, dayLabel, money, monthLabel, shiftMonth, today, type Category, type Currency,
  type Recurring, type RecurringInput } from '../api.ts'
import DueList, { dueSoon } from '../components/DueList.tsx'
import { Icon, Loading, Modal, Segmented, useToast, wait } from '../components/ui.tsx'
import { useMe } from '../me.ts'
import { useLoad } from '../useLoad.ts'

const KINDS = ['expense', 'income'] as const

// Rent, salary, internet: set up once. Each month's entry shows as due (here and on the dashboard) until it is
// added with a tap or skipped.
export default function Repeating() {
  const items = useLoad(api.listRecurring)
  const categories = useLoad(api.listCategories)
  const [editing, setEditing] = useState<Recurring | 'new' | null>(null)
  const [leaving, setLeaving] = useState<number>()
  const [error, setError] = useState<string>()
  const toast = useToast()

  async function remove(r: Recurring) {
    if (!confirm(`Stop repeating "${r.title}"? Entries already added stay.`)) return
    setLeaving(r.id)
    try {
      await Promise.all([api.deleteRecurring(r.id), wait(250)])
      toast(`Stopped "${r.title}"`)
      items.reload()
    } catch (err) {
      setLeaving(undefined)
      setError((err as Error).message)
    }
  }

  if (items.error ?? categories.error) return <p role="alert" className="error">{items.error ?? categories.error}</p>
  if (!items.data || !categories.data) return <Loading />
  const due = dueSoon(items.data)

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <p className="muted small" style={{ margin: 0 }}>Every month</p>
          <h1>Repeating</h1>
        </div>
        <button className="btn btn-primary" onClick={() => setEditing('new')}><Icon name="plus" /> New</button>
      </div>
      {error && <p role="alert" className="error">{error}</p>}

      {due.length > 0 && (
        <section className="card">
          <div className="card-head"><h2>Due soon</h2></div>
          <DueList items={due} onChange={items.reload} />
        </section>
      )}

      <section className="card">
        <div className="card-head"><h2>All repeating items</h2></div>
        {items.data.length === 0 ? (
          <p className="empty">Nothing repeating yet. Add rent, salary or a subscription once, and it shows up when it's due.</p>
        ) : (
          <div className="tx-list">
            {items.data.map((r) => {
              const color = r.kind === 'income' ? '#c6f432' : categoryColor(r.category_id!)
              return (
                <div className={`tx ${leaving === r.id ? 'leaving' : ''}`} key={r.id}>
                  <div className="tx-icon" style={{ background: `${color}22`, color }}><Icon name="repeat" /></div>
                  <div style={{ minWidth: 0 }}>
                    <div className="tx-title">{r.title}</div>
                    <div className="muted small">
                      {r.kind === 'income' ? (r.salary ? 'Salary' : 'Income') : r.category} · day {r.day} · next {dayLabel(r.next_due)}
                    </div>
                  </div>
                  <div className={`tx-amount ${r.kind === 'income' ? 'positive' : ''}`}>
                    {r.kind === 'income' ? '+' : '−'}{money(r.amount, r.currency)}
                  </div>
                  <div className="tx-actions">
                    <button className="icon-btn" aria-label={`Edit ${r.title}`} onClick={() => setEditing(r)}><Icon name="edit" size={16} /></button>
                    <button className="icon-btn danger" aria-label={`Delete ${r.title}`} onClick={() => remove(r)}><Icon name="trash" size={16} /></button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      <Modal open={editing !== null} title={editing === 'new' ? 'New repeating item' : 'Edit repeating item'} onClose={() => setEditing(null)}>
        <RecurringForm
          key={editing === 'new' ? 'new' : editing?.id}
          initial={editing === 'new' || editing === null ? undefined : editing}
          categories={categories.data}
          onSubmit={async (input) => {
            if (editing === 'new') await api.createRecurring(input)
            else if (editing) await api.updateRecurring(editing.id, input)
            toast(editing === 'new' ? `"${input.title}" will repeat every month` : 'Saved')
            setEditing(null)
            items.reload()
          }}
        />
      </Modal>
    </div>
  )
}

// the first month to add: this month if the day hasn't passed yet, otherwise next month
const firstMonth = (day: number) => {
  const now = today()
  return Number(now.slice(8)) <= day ? now.slice(0, 7) : shiftMonth(now.slice(0, 7), 1)
}

function RecurringForm({ initial, categories, onSubmit }: {
  initial?: Recurring
  categories: Category[]
  onSubmit: (input: RecurringInput) => Promise<void>
}) {
  const { main_currency } = useMe()
  const [kind, setKind] = useState<'expense' | 'income'>(initial?.kind ?? 'expense')
  const [title, setTitle] = useState(initial?.title ?? '')
  const [amount, setAmount] = useState(initial ? String(initial.amount) : '')
  const [currency, setCurrency] = useState<Currency>(initial?.currency ?? main_currency)
  const [categoryId, setCategoryId] = useState(initial?.category_id ? String(initial.category_id) : '')
  const [day, setDay] = useState(String(initial?.day ?? 1))
  const [salary, setSalary] = useState(initial?.salary ?? false)
  const [month, setMonth] = useState(initial?.next_month ?? firstMonth(1))
  const [monthTouched, setMonthTouched] = useState(!!initial)
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)

  function changeDay(value: string) {
    setDay(value)
    if (!monthTouched && Number(value) >= 1 && Number(value) <= 31) setMonth(firstMonth(Number(value)))
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(undefined)
    try {
      await onSubmit({
        kind, title, amount: Number(amount), currency, day: Number(day), next_month: month,
        category_id: kind === 'expense' ? Number(categoryId) : null, salary: kind === 'income' && salary,
      })
    } catch (err) {
      setError((err as Error).message)
      setSaving(false)
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      <Segmented label="Expense or income" value={kind} options={KINDS} onChange={setKind} />
      <label className="field">
        Title
        <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={100} autoFocus
               placeholder={kind === 'expense' ? 'e.g. Rent' : 'e.g. Salary'} />
      </label>
      <div className="field">
        <span className="spread">Usual amount <Segmented label="Currency" value={currency} options={CURRENCIES} onChange={setCurrency} /></span>
        <input type="number" aria-label="Usual amount" step={currency === 'IQD' ? 1 : 0.01} min={currency === 'IQD' ? 1 : 0.01}
               value={amount} onChange={(e) => setAmount(e.target.value)} required placeholder={currency === 'IQD' ? '500000' : '0.00'} />
      </div>
      {kind === 'expense' && (
        <label className="field">
          Category
          <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} required>
            <option value="">Choose a category</option>
            {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>
      )}
      {kind === 'income' && (
        <label className="row small">
          <input type="checkbox" checked={salary} onChange={(e) => setSalary(e.target.checked)} />
          Salary: each one starts a new month on the day it arrives
        </label>
      )}
      <div className="form-row">
        <label className="field">
          Day of the month
          <input type="number" min={1} max={31} step={1} value={day} onChange={(e) => changeDay(e.target.value)} required />
        </label>
        <label className="field">
          {initial ? 'Next month to add' : 'First month to add'}
          <input type="month" value={month} required pattern="\d{4}-\d{2}" placeholder="2026-12" onChange={(e) => { setMonth(e.target.value); setMonthTouched(true) }} />
        </label>
      </div>
      <p className="muted small" style={{ margin: 0 }}>
        Shows as due on day {day || '…'} of every month{Number(day) > 28 ? ' (or the last day, in shorter months)' : ''}, starting{' '}
        {month ? monthLabel(month) : '…'}. You confirm each one before it's added.
      </p>
      {error && <p role="alert" className="error small">{error}</p>}
      <button className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : initial ? 'Save' : 'Start repeating'}</button>
    </form>
  )
}
