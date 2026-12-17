import { categoryColor, convert, dayLabel, money, rateLabel, type Entry } from '../api.ts'
import { useMe } from '../me.ts'
import { Icon } from './ui.tsx'

type Props = {
  entries: Entry[]
  onEdit?: (entry: Entry) => void
  onDelete?: (entry: Entry) => void
  empty?: string
  leaving?: string // key of the row playing its delete animation
  fresh?: string // key of the row just added or edited, which flashes once
}

export const entryKey = (e: Entry) => `${e.kind}-${e.id}`

// Rows like a bank app: coloured icon, title, category and date, amount on the right.
export default function TransactionList({ entries, onEdit, onDelete, empty = 'Nothing here yet.', leaving, fresh }: Props) {
  const { main_currency: main } = useMe()
  if (entries.length === 0) return <p className="empty">{empty}</p>
  return (
    <div className="tx-list">
      {entries.map((e) => {
        const key = entryKey(e)
        const color = e.kind === 'income' ? '#c6f432' : categoryColor(e.category_id!)
        // a pending row has no rate yet (the server sets it when it arrives) and can't be edited until then
        return (
          <div className={`tx ${key === leaving ? 'leaving' : ''} ${key === fresh ? 'fresh' : ''}`} key={key}>
            <div className="tx-icon" style={{ background: `${color}22`, color }}>
              {e.kind === 'income' ? <Icon name="income" /> : (e.category ?? '?')[0].toUpperCase()}
            </div>
            <div style={{ minWidth: 0 }}>
              <div className="tx-title">{e.title}</div>
              <div className="muted small">
                {e.kind === 'income' ? (e.salary ? 'Salary' : 'Income') : e.category}{e.paid_from_name && ` · from ${e.paid_from_name}`} · {dayLabel(e.date)}
                {e.pending && <span className="chip pending-chip">Waiting to sync</span>}
              </div>
            </div>
            <div className={`tx-amount ${e.kind === 'income' ? 'positive' : ''}`}>
              {e.kind === 'income' ? '+' : '−'}{money(e.amount, e.currency)}
              {e.currency !== main && e.rate > 0 && (
                <div className="muted small" title={`at 1 USD = ${rateLabel(e.rate)} IQD`}>
                  ≈ {money(convert(e.amount, e.currency, main, e.rate), main)}
                </div>
              )}
            </div>
            {(onEdit || onDelete) && !e.pending && (
              <div className="tx-actions">
                {onEdit && (
                  <button className="icon-btn" onClick={() => onEdit(e)} aria-label={`Edit ${e.title}`}>
                    <Icon name="edit" size={16} />
                  </button>
                )}
                {onDelete && (
                  <button className="icon-btn danger" onClick={() => onDelete(e)} aria-label={`Delete ${e.title}`}>
                    <Icon name="trash" size={16} />
                  </button>
                )}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
