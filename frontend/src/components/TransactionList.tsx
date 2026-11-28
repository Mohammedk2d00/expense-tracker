import { categoryColor, dayLabel, money, type Entry } from '../api.ts'
import { Icon } from './ui.tsx'

type Props = {
  entries: Entry[]
  onEdit?: (entry: Entry) => void
  onDelete?: (entry: Entry) => void
  empty?: string
}

// Rows like a bank app: coloured icon, title, category and date, amount on the right.
export default function TransactionList({ entries, onEdit, onDelete, empty = 'Nothing here yet.' }: Props) {
  if (entries.length === 0) return <p className="empty">{empty}</p>
  return (
    <div className="tx-list">
      {entries.map((e) => {
        const color = e.kind === 'income' ? '#c6f432' : categoryColor(e.category_id!)
        return (
          <div className="tx" key={`${e.kind}-${e.id}`}>
            <div className="tx-icon" style={{ background: `${color}22`, color }}>
              {e.kind === 'income' ? <Icon name="income" /> : e.category![0].toUpperCase()}
            </div>
            <div style={{ minWidth: 0 }}>
              <div className="tx-title">{e.title}</div>
              <div className="muted small">{e.kind === 'income' ? 'Income' : e.category} · {dayLabel(e.date)}</div>
            </div>
            <div className={`tx-amount ${e.kind === 'income' ? 'positive' : ''}`}>
              {e.kind === 'income' ? '+' : '−'}{money(e.amount)}
            </div>
            {(onEdit || onDelete) && (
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
