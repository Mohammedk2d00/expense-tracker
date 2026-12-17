import { useState, type FormEvent } from 'react'
import { CURRENCIES, today, type Category, type Currency, type Entry, type EntryInput } from '../api.ts'
import { useMe } from '../me.ts'
import { Segmented } from './ui.tsx'

type Props = {
  categories?: Category[] // given for expenses, left out for income
  initial?: Entry
  submitLabel: string
  onSubmit: (input: EntryInput) => Promise<void>
}

// Add or edit one expense or income (inside a Modal).
export default function EntryForm({ categories, initial, submitLabel, onSubmit }: Props) {
  const { main_currency } = useMe()
  const [title, setTitle] = useState(initial?.title ?? '')
  const [amount, setAmount] = useState(initial ? String(initial.amount) : '')
  const [date, setDate] = useState(initial?.date ?? today())
  const [categoryId, setCategoryId] = useState(initial?.category_id ? String(initial.category_id) : '')
  const [currency, setCurrency] = useState<Currency>(initial?.currency ?? main_currency)
  const [salary, setSalary] = useState(initial?.salary ?? false)
  const [paidFrom, setPaidFrom] = useState(initial?.paid_from ? String(initial.paid_from) : '')
  const savings = categories?.filter((c) => c.kind === 'savings') ?? []
  // only spending can be paid from savings (the server checks this too)
  const canPayFromSavings = savings.length > 0 && categories?.find((c) => String(c.id) === categoryId)?.kind === 'spending'
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(undefined)
    try {
      await onSubmit({
        title,
        amount: Number(amount),
        date,
        currency,
        ...(categories ? { category_id: Number(categoryId), paid_from: canPayFromSavings && paidFrom ? Number(paidFrom) : null } : { salary }),
      })
    } catch (err) {
      setError((err as Error).message)
      setSaving(false)
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      <label className="field">
        Title
        <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={100} autoFocus
               placeholder={categories ? 'e.g. Groceries' : 'e.g. Salary'} />
      </label>
      <div className="form-row">
        <div className="field">
          <span className="spread">Amount <Segmented label="Currency" value={currency} options={CURRENCIES} onChange={setCurrency} /></span>
          <input type="number" step={currency === 'IQD' ? 1 : 0.01} min={currency === 'IQD' ? 1 : 0.01} value={amount}
                 onChange={(e) => setAmount(e.target.value)} required placeholder={currency === 'IQD' ? '25000' : '0.00'}
                 aria-label="Amount" />
        </div>
        <label className="field">
          Date
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
        </label>
      </div>
      {categories && (
        <label className="field">
          Category
          <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} required>
            <option value="">Choose a category</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
        </label>
      )}
      {!categories && (
        <label className="row small">
          <input type="checkbox" checked={salary} onChange={(e) => setSalary(e.target.checked)} />
          Salary: a new month starts on this day
        </label>
      )}
      {canPayFromSavings && (
        <label className="field">
          Paid from
          <select value={paidFrom} onChange={(e) => setPaidFrom(e.target.value)}>
            <option value="">Not from savings</option>
            {savings.map((c) => (
              <option key={c.id} value={c.id}>{c.name} savings</option>
            ))}
          </select>
          <span className="muted small">Money you put aside earlier: Left doesn't go down again.</span>
        </label>
      )}
      {error && <p role="alert" className="error small">{error}</p>}
      <button className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : submitLabel}</button>
    </form>
  )
}
