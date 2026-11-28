import { useState, type FormEvent } from 'react'
import type { Category, Entry, EntryInput } from '../api.ts'

type Props = {
  categories?: Category[] // given for expenses, left out for income
  initial?: Entry
  submitLabel: string
  onSubmit: (input: EntryInput) => Promise<void>
}

const today = () => new Date().toISOString().slice(0, 10)

// Add or edit one expense or income (inside a Modal).
export default function EntryForm({ categories, initial, submitLabel, onSubmit }: Props) {
  const [title, setTitle] = useState(initial?.title ?? '')
  const [amount, setAmount] = useState(initial ? String(initial.amount) : '')
  const [date, setDate] = useState(initial?.date ?? today())
  const [categoryId, setCategoryId] = useState(initial?.category_id ? String(initial.category_id) : '')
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
        ...(categories ? { category_id: Number(categoryId) } : {}),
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
        <label className="field">
          Amount ($)
          <input type="number" step="0.01" min="0.01" value={amount} onChange={(e) => setAmount(e.target.value)}
                 required placeholder="0.00" />
        </label>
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
      {error && <p role="alert" className="error small">{error}</p>}
      <button className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : submitLabel}</button>
    </form>
  )
}
