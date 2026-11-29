import { useEffect, useState, type FormEvent } from 'react'
import { api, categoryColor, type Category, type CategoryKind } from '../api.ts'
import { Icon, Loading, Segmented, useToast, wait } from '../components/ui.tsx'
import { useLoad } from '../useLoad.ts'

export default function Categories() {
  const categories = useLoad(api.listCategories)
  const [name, setName] = useState('')
  const [kind, setKind] = useState<CategoryKind>('spending')
  const [error, setError] = useState<string>()
  const [leaving, setLeaving] = useState<number>()
  const toast = useToast()
  useEffect(() => setLeaving(undefined), [categories.data])

  // run an API call, show its error if it fails, refresh the list if it works
  async function run(action: () => Promise<unknown>) {
    setError(undefined)
    try {
      await action()
      categories.reload()
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    }
  }

  async function add(e: FormEvent) {
    e.preventDefault()
    if (await run(() => api.createCategory(name, kind))) {
      toast(`Added "${name.trim()}"${kind === 'savings' ? ' (savings)' : ''}`)
      setName('')
    }
  }

  async function remove(c: Category) {
    if (!confirm(`Delete category "${c.name}"?`)) return
    setLeaving(c.id) // the chip shrinks away while the request runs; it comes back if the delete is refused
    if (await run(() => Promise.all([api.deleteCategory(c.id), wait(250)]))) toast(`Deleted "${c.name}"`)
    else setLeaving(undefined)
  }

  return (
    <div className="stack">
      <div className="page-head"><h1>Categories</h1></div>
      <section className="card stack">
        <form className="row" onSubmit={add}>
          <input className="input" aria-label="New category" placeholder={kind === 'savings' ? 'e.g. Car fund' : 'New category, e.g. Groceries'}
                 value={name} onChange={(e) => setName(e.target.value)} required maxLength={50} />
          <Segmented label="Category type" value={kind} options={['spending', 'savings'] as const} onChange={setKind} />
          <button className="btn btn-primary"><Icon name="plus" /> Add</button>
        </form>
        {(error ?? categories.error) && <p role="alert" className="error small">{error ?? categories.error}</p>}
        {!categories.data ? (
          <Loading />
        ) : categories.data.length === 0 ? (
          <p className="empty">No categories yet.</p>
        ) : (
          <div className="chips">
            {categories.data.map((c) => (
              <span className={`tag ${leaving === c.id ? 'leaving' : ''}`} key={c.id}>
                {c.kind === 'savings' ? <Icon name="piggy" size={14} /> : <span className="dot" style={{ background: categoryColor(c.id) }} />}
                {c.name}
                <button className="icon-btn danger" onClick={() => remove(c)} aria-label={`Delete ${c.name}`}>
                  <Icon name="x" size={14} />
                </button>
              </span>
            ))}
          </div>
        )}
        <p className="muted small" style={{ margin: 0 }}>
          <strong>Savings</strong> categories hold money you put aside (add to them like an expense): they count as
          "Put aside" instead of "Spent", and a goal can track one. A category that still has entries can't be deleted.
        </p>
      </section>
    </div>
  )
}
