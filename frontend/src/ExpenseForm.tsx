import { useState, type FormEvent } from 'react'
import type { Category, ExpenseInput } from './api.ts'

type Props = {
  categories: Category[]
  initial?: ExpenseInput
  submitLabel: string
  onSubmit: (input: ExpenseInput) => Promise<void>
}

type Fields = { title: string; price: string; category_id: string; spent_on: string }

const today = () => new Date().toISOString().slice(0, 10)

// Shared by "add expense" (starts empty, clears after saving) and "edit expense" (starts with initial).
export default function ExpenseForm({ categories, initial, submitLabel, onSubmit }: Props) {
  const empty: Fields = { title: '', price: '', category_id: '', spent_on: today() }
  const [fields, setFields] = useState<Fields>(
    initial ? { ...initial, price: String(initial.price), category_id: String(initial.category_id) } : empty,
  )
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)

  const set = (name: keyof Fields) => (e: { target: { value: string } }) =>
    setFields({ ...fields, [name]: e.target.value })

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(undefined)
    try {
      await onSubmit({ ...fields, price: Number(fields.price), category_id: Number(fields.category_id) })
      if (!initial) setFields(empty)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit}>
      <div className="grid">
        <input aria-label="Title" placeholder="Title" value={fields.title} onChange={set('title')} required maxLength={100} />
        <input aria-label="Price" type="number" placeholder="Price" step="0.01" min="0.01"
               value={fields.price} onChange={set('price')} required />
        <select aria-label="Category" value={fields.category_id} onChange={set('category_id')} required>
          <option value="">Category</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
        <input aria-label="Date" type="date" value={fields.spent_on} onChange={set('spent_on')} required />
        <button aria-busy={saving} disabled={saving}>{submitLabel}</button>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
    </form>
  )
}
