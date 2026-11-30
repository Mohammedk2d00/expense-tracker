import { useState, type FormEvent } from 'react'
import { api, categoryColor, dayLabel, money, today, type Recurring } from '../api.ts'
import { Icon, Modal, useToast } from './ui.tsx'

// Repeating items whose next entry is due: overdue ones and those due within the next week.
export const dueSoon = (items: Recurring[]) => {
  const week = new Date()
  week.setDate(week.getDate() + 7)
  const limit = `${week.getFullYear()}-${String(week.getMonth() + 1).padStart(2, '0')}-${String(week.getDate()).padStart(2, '0')}`
  return items.filter((r) => r.next_due <= limit)
}

// Each due item: "Add" opens a small form with the usual amount and the due date (change them if this month differs),
// "Skip" moves on to next month without adding anything.
export default function DueList({ items, onChange }: { items: Recurring[]; onChange: () => void }) {
  const [adding, setAdding] = useState<Recurring | null>(null)
  const [error, setError] = useState<string>()
  const toast = useToast()

  async function skip(r: Recurring) {
    setError(undefined)
    try {
      await api.skipRecurring(r)
      toast(`Skipped "${r.title}" this month`)
      onChange()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  return (
    <>
      {error && <p role="alert" className="error small">{error}</p>}
      <div className="tx-list">
        {items.map((r) => {
          const color = r.kind === 'income' ? '#c6f432' : categoryColor(r.category_id!)
          const late = r.next_due < today()
          return (
            <div className="tx due" key={r.id}>
              <div className="tx-icon" style={{ background: `${color}22`, color }}><Icon name="repeat" /></div>
              <div style={{ minWidth: 0 }}>
                <div className="tx-title">{r.title}</div>
                <div className="muted small">
                  {r.kind === 'income' ? 'Income' : r.category} · <span className={late ? 'negative' : ''}>
                    {late ? 'was due' : 'due'} {dayLabel(r.next_due)}
                  </span>
                </div>
              </div>
              <div className={`tx-amount ${r.kind === 'income' ? 'positive' : ''}`}>
                {r.kind === 'income' ? '+' : '−'}{money(r.amount, r.currency)}
              </div>
              <div className="tx-actions">
                <button className="btn btn-primary btn-sm" onClick={() => setAdding(r)} aria-label={`Add ${r.title}`}>Add</button>
                <button className="btn btn-sm" onClick={() => skip(r)} aria-label={`Skip ${r.title}`}>Skip</button>
              </div>
            </div>
          )
        })}
      </div>
      <Modal open={adding !== null} title={adding ? `Add ${adding.title}` : ''} onClose={() => setAdding(null)}>
        {adding && (
          <AddForm key={`${adding.id}-${adding.next_month}`} item={adding} onDone={() => {
            toast(`Added "${adding.title}"`)
            setAdding(null)
            onChange()
          }} />
        )}
      </Modal>
    </>
  )
}

function AddForm({ item, onDone }: { item: Recurring; onDone: () => void }) {
  const [amount, setAmount] = useState(String(item.amount))
  const [date, setDate] = useState(item.next_due)
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(undefined)
    try {
      await api.addRecurring(item, Number(amount), date)
      onDone()
    } catch (err) {
      setError((err as Error).message)
      setSaving(false)
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      <div className="form-row">
        <label className="field">
          Amount ({item.currency})
          <input type="number" step={item.currency === 'IQD' ? 1 : 0.01} min={item.currency === 'IQD' ? 1 : 0.01}
                 value={amount} onChange={(e) => setAmount(e.target.value)} required autoFocus />
        </label>
        <label className="field">
          Date
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
        </label>
      </div>
      {error && <p role="alert" className="error small">{error}</p>}
      <button className="btn btn-primary" disabled={saving}>
        {saving ? 'Saving…' : item.kind === 'income' ? 'Add income' : 'Add expense'}
      </button>
    </form>
  )
}
