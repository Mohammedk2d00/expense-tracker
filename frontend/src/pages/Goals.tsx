import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, CURRENCIES, money, type Category, type Currency, type Goal, type GoalInput } from '../api.ts'
import { Icon, Loading, Modal, Money, Progress, Segmented, useToast, wait } from '../components/ui.tsx'
import { useMe } from '../me.ts'
import { useLoad } from '../useLoad.ts'

// A goal ("Car: 5,000 USD") tracks one savings category: everything added to that category, in any currency,
// counts toward it, converted to the goal's currency with each entry's own rate.
export default function Goals() {
  const goals = useLoad(api.listGoals)
  const categories = useLoad(api.listCategories)
  const [editing, setEditing] = useState<Goal | 'new' | null>(null)
  const [leaving, setLeaving] = useState<number>()
  const [error, setError] = useState<string>()
  const toast = useToast()

  const savings = (categories.data ?? []).filter((c) => c.kind === 'savings')
  const taken = new Set(goals.data?.map((g) => g.category_id))
  const free = savings.filter((c) => !taken.has(c.id))

  async function remove(g: Goal) {
    if (!confirm(`Delete the goal "${g.name}"? The savings category and its money stay.`)) return
    setLeaving(g.id)
    try {
      await Promise.all([api.deleteGoal(g.id), wait(250)])
      toast(`Deleted "${g.name}"`)
      goals.reload()
    } catch (err) {
      setLeaving(undefined)
      setError((err as Error).message)
    }
  }

  if (goals.error ?? categories.error) return <p role="alert" className="error">{goals.error ?? categories.error}</p>
  if (!goals.data || !categories.data) return <Loading />

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <p className="muted small" style={{ margin: 0 }}>Savings goals</p>
          <h1>Goals</h1>
        </div>
        <button className="btn btn-primary" onClick={() => setEditing('new')} disabled={free.length === 0}>
          <Icon name="plus" /> New goal
        </button>
      </div>

      {savings.length === 0 && (
        <p className="card">
          A goal follows a <strong>savings category</strong>. <Link to="/categories" className="positive">Create one</Link> (choose
          "savings"), then put money into it from the Expenses page.
        </p>
      )}
      {error && <p role="alert" className="error">{error}</p>}
      {goals.data.length === 0 && savings.length > 0 && <p className="card empty">No goals yet.</p>}

      <div className="grid cards">
        {goals.data.map((g) => {
          const pct = Math.min(100, (g.saved / g.target) * 100)
          return (
            <section className={`card stack goal ${leaving === g.id ? 'leaving' : ''}`} key={g.id}>
              <div className="spread">
                <h2 className="row"><Icon name="flag" size={16} />{g.name}</h2>
                {g.saved >= g.target ? <span className="chip good">Reached!</span> : <span className="chip">{pct.toFixed(0)}%</span>}
              </div>
              <div>
                <div className="stat-value" style={{ marginTop: 0 }}><Money value={g.saved} currency={g.currency} /></div>
                <span className="muted small">
                  of {money(g.target, g.currency)} · {g.saved >= g.target ? 'done' : `${money(g.target - g.saved, g.currency)} to go`}
                </span>
              </div>
              <Progress spent={g.saved} limit={g.target} goal />
              <div className="spread">
                <span className="muted small row"><Icon name="piggy" size={14} /> from "{g.category}"</span>
                <div className="tx-actions">
                  <button className="icon-btn" aria-label={`Edit ${g.name}`} onClick={() => setEditing(g)}><Icon name="edit" size={16} /></button>
                  <button className="icon-btn danger" aria-label={`Delete ${g.name}`} onClick={() => remove(g)}><Icon name="trash" size={16} /></button>
                </div>
              </div>
            </section>
          )
        })}
      </div>

      <Modal open={editing !== null} title={editing === 'new' ? 'New goal' : 'Edit goal'} onClose={() => setEditing(null)}>
        <GoalForm
          key={editing === 'new' ? 'new' : editing?.id}
          initial={editing === 'new' || editing === null ? undefined : editing}
          choices={editing && editing !== 'new' ? [...free, ...savings.filter((c) => c.id === editing.category_id)] : free}
          onSubmit={async (input) => {
            if (editing === 'new') await api.createGoal(input)
            else if (editing) await api.updateGoal(editing.id, input)
            toast(editing === 'new' ? `Goal "${input.name}" created` : 'Goal saved')
            setEditing(null)
            goals.reload()
          }}
        />
      </Modal>
    </div>
  )
}

function GoalForm({ initial, choices, onSubmit }: {
  initial?: Goal
  choices: Category[]
  onSubmit: (input: GoalInput) => Promise<void>
}) {
  const { main_currency } = useMe()
  const [name, setName] = useState(initial?.name ?? '')
  const [target, setTarget] = useState(initial ? String(initial.target) : '')
  const [currency, setCurrency] = useState<Currency>(initial?.currency ?? main_currency)
  const [categoryId, setCategoryId] = useState(String(initial?.category_id ?? choices[0]?.id ?? ''))
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(undefined)
    try {
      await onSubmit({ name, target: Number(target), currency, category_id: Number(categoryId) })
    } catch (err) {
      setError((err as Error).message)
      setSaving(false)
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      <label className="field">
        Goal
        <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} autoFocus placeholder="e.g. New car" />
      </label>
      <div className="field">
        <span className="spread">Target <Segmented label="Goal currency" value={currency} options={CURRENCIES} onChange={setCurrency} /></span>
        <input type="number" aria-label="Target amount" step={currency === 'IQD' ? 1 : 0.01} min={currency === 'IQD' ? 1 : 0.01}
               value={target} onChange={(e) => setTarget(e.target.value)} required placeholder={currency === 'IQD' ? '7500000' : '5000'} />
      </div>
      <label className="field">
        Savings category it follows
        <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} required>
          {choices.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </label>
      {error && <p role="alert" className="error small">{error}</p>}
      <button className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : initial ? 'Save goal' : 'Create goal'}</button>
    </form>
  )
}
