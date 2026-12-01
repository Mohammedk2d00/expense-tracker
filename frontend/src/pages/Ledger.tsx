import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, entryApi, exportUrl, OfflineError, type Entry, type Filters } from '../api.ts'
import { lastBasics, queue, toEntry, usePending } from '../outbox.ts'
import { useMe } from '../me.ts'
import EntryForm from '../components/EntryForm.tsx'
import TransactionList, { entryKey } from '../components/TransactionList.tsx'
import { Icon, Loading, Modal, Money, useToast, wait } from '../components/ui.tsx'
import { useLoad } from '../useLoad.ts'

const FILTER_KEYS = ['category', 'from', 'to', 'q'] as const
const PAGE = 50 // rows per "Load more"

// The Expenses page and the Income page: the same list, filters and add/edit dialog.
// Income has no categories, so the category pills and field are left out for it.
export default function Ledger({ kind }: { kind: 'expense' | 'income' }) {
  const isExpense = kind === 'expense'
  const label = isExpense ? 'expense' : 'income'
  const source = entryApi[kind]

  // filters live in the URL (?category=1&q=pizza), so a filtered view survives a refresh or a bookmark
  const [params, setParams] = useSearchParams()
  const filters: Filters = Object.fromEntries(FILTER_KEYS.map((k) => [k, params.get(k) ?? '']))
  // show the newest PAGE rows; "Load more" raises the limit (the header total comes from the summary, so it always
  // covers everything matching the filters, not only the rows on screen)
  const [limit, setLimit] = useState(PAGE)
  const entries = useLoad(() => source.list({ ...filters, limit }), [kind, params.toString(), limit])
  const summary = useLoad(() => source.summary(filters), [kind, params.toString()])
  const categories = useLoad(api.listCategories)
  // offline and never loaded: the names saved for offline use, so an expense can still be added
  const categoryList = categories.data ?? lastBasics()?.categories ?? []
  const pending = usePending().filter((p) => p.kind === kind).map(toEntry).reverse()
  const [editing, setEditing] = useState<Entry | 'new' | null>(null)
  const [error, setError] = useState<string>()
  const [leaving, setLeaving] = useState<string>()
  const [fresh, setFresh] = useState<string>()
  const toast = useToast()
  // new data has arrived: the deleted row is gone, so stop marking it (ids can be reused later)
  useEffect(() => setLeaving(undefined), [entries.data])

  function setFilter(key: (typeof FILTER_KEYS)[number], value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setLimit(PAGE)
    setParams(next, { replace: true })
  }

  async function remove(e: Entry) {
    if (!confirm(`Delete "${e.title}"?`)) return
    setError(undefined)
    setLeaving(entryKey(e)) // the row slides out while the delete request runs
    try {
      await Promise.all([source.remove(e.id), wait(320)])
      toast(`Deleted "${e.title}"`)
      entries.reload()
      summary.reload()
    } catch (err) {
      setLeaving(undefined)
      setError((err as Error).message)
    }
  }

  const { main_currency: main } = useMe()
  const rows = [...pending, ...(entries.data ?? [])]
  const count = (summary.data?.count ?? entries.data?.length ?? 0) + pending.length
  const total = summary.data?.total ?? 0 // main currency, each row converted with its own day's rate
  const noCategories = isExpense && categories.data?.length === 0

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <p className="muted small" style={{ margin: 0 }}>
            {params.size ? 'Filtered total' : 'All time'} · {count} {count === 1 ? 'entry' : 'entries'}
          </p>
          <h1>{isExpense ? 'Expenses' : 'Income'} <Money value={total} currency={summary.data?.currency ?? main} className={isExpense ? 'muted' : 'positive'} /></h1>
        </div>
        <div className="row">
          <a className="btn" href={exportUrl(kind, filters)} download aria-label={`Export ${label} as CSV`}>
            <Icon name="income" size={16} /> Export CSV
          </a>
          <button className="btn btn-primary" onClick={() => setEditing('new')} disabled={noCategories}>
            <Icon name="plus" /> Add {label}
          </button>
        </div>
      </div>

      {noCategories && (
        <p className="card">Expenses need a category. <Link to="/categories" className="positive">Add one first</Link>.</p>
      )}

      <section className="card stack">
        {isExpense && (
          <div className="pills" role="group" aria-label="Filter by category">
            <button className={`pill ${!filters.category ? 'active' : ''}`} onClick={() => setFilter('category', '')}>All</button>
            {categories.data?.map((c) => (
              <button key={c.id} className={`pill ${filters.category === String(c.id) ? 'active' : ''}`}
                      onClick={() => setFilter('category', String(c.id))}>
                {c.kind === 'savings' && <Icon name="piggy" size={14} />} {c.name}
              </button>
            ))}
          </div>
        )}
        <div className="filters">
          <label className="search">
            <Icon name="search" size={16} />
            <input className="input" type="search" placeholder="Search title" aria-label="Search title"
                   value={filters.q} onChange={(e) => setFilter('q', e.target.value)} />
          </label>
          <input className="input" type="date" aria-label="From date" value={filters.from}
                 onChange={(e) => setFilter('from', e.target.value)} />
          <span className="muted">to</span>
          <input className="input" type="date" aria-label="To date" value={filters.to}
                 onChange={(e) => setFilter('to', e.target.value)} />
          {params.size > 0 && <button className="btn" onClick={() => setParams({}, { replace: true })}>Clear</button>}
        </div>

        {(entries.error ?? error) && <p role="alert" className="error">{entries.error ?? error}</p>}
        {entries.data === undefined && !entries.error && !pending.length ? (
          <Loading />
        ) : (
          <TransactionList
            entries={rows}
            onEdit={setEditing}
            onDelete={remove}
            leaving={leaving}
            fresh={fresh}
            empty={params.size ? 'Nothing matches these filters.' : `No ${label} yet.`}
          />
        )}
        {entries.data && rows.length < count && (
          <button className="btn" onClick={() => setLimit((l) => l + PAGE)}>
            Load more ({count - rows.length} older)
          </button>
        )}
      </section>

      <Modal open={editing !== null} title={editing === 'new' ? `Add ${label}` : `Edit ${label}`} onClose={() => setEditing(null)}>
        <EntryForm
          key={editing === 'new' ? 'new' : editing?.id}
          categories={isExpense ? categoryList : undefined}
          initial={editing === 'new' || editing === null ? undefined : editing}
          submitLabel={editing === 'new' ? `Add ${label}` : 'Save changes'}
          onSubmit={async (input) => {
            let saved
            try {
              saved = editing === 'new' ? await source.create(input) : await source.update((editing as Entry).id, input)
            } catch (err) {
              if (!(err instanceof OfflineError) || editing !== 'new') throw err
              queue(kind, input, categoryList) // no connection: keep it and send it when back online
              toast("Saved offline: it will be sent when you're back online")
              setEditing(null)
              return
            }
            setFresh(`${kind}-${saved.id}`)
            toast(editing === 'new' ? `${isExpense ? 'Expense' : 'Income'} added` : 'Changes saved')
            setEditing(null)
            entries.reload()
            summary.reload()
          }}
        />
      </Modal>
    </div>
  )
}
