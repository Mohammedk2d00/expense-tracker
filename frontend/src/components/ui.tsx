import { useEffect, useRef, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { money, monthLabel } from '../api.ts'

// ---------- icons: small inline SVGs, so no icon library is needed ----------

const PATHS = {
  grid: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
  list: 'M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01',
  income: 'M12 3v12m0 0-4-4m4 4 4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2',
  target: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  tag: 'M3 12V4a1 1 0 0 1 1-1h8l9 9-9 9zM7.5 7.5h.01',
  plus: 'M12 5v14M5 12h14',
  edit: 'M4 20h4L19 9l-4-4L4 16z',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  left: 'M15 6l-6 6 6 6',
  right: 'M9 6l6 6-6 6',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4',
  x: 'M6 6l12 12M18 6 6 18',
  wallet: 'M3 7a2 2 0 0 1 2-2h13v4M3 7v10a2 2 0 0 0 2 2h15V9H5a2 2 0 0 1-2-2zM16 14h.01',
}
export type IconName = keyof typeof PATHS

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

// ---------- money: "$1,234" with the cents dimmed ----------

export function Money({ value, className }: { value: number; className?: string }) {
  const [whole, cents] = money(value).split('.')
  return (
    <span className={className}>
      {whole}
      <span className="cents">.{cents}</span>
    </span>
  )
}

// ---------- month switcher: ← November 2026 → ----------

export function MonthSwitch({ month, prev, next, to }: { month: string; prev: string; next: string; to: string }) {
  return (
    <div className="month-switch">
      <Link className="icon-btn" to={`${to}?month=${prev}`} aria-label="Previous month"><Icon name="left" /></Link>
      <span>{monthLabel(month)}</span>
      <Link className="icon-btn" to={`${to}?month=${next}`} aria-label="Next month"><Icon name="right" /></Link>
    </div>
  )
}

// ---------- modal: the browser's own <dialog>, which handles focus and the Esc key ----------

export function Modal({ open, title, onClose, children }: {
  open: boolean
  title: string
  onClose: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (open) ref.current?.showModal()
    else ref.current?.close()
  }, [open])
  return (
    <dialog ref={ref} onClose={onClose} aria-label={title}>
      <div className="card-head">
        <h2>{title}</h2>
        <button className="icon-btn" onClick={onClose} aria-label="Close"><Icon name="x" /></button>
      </div>
      {open && children}
    </dialog>
  )
}

// ---------- budget progress bar: lime, amber from 80%, red when over ----------

export function Progress({ spent, limit }: { spent: number; limit: number }) {
  const ratio = spent / limit
  return (
    <div className={`progress ${ratio > 1 ? 'over' : ratio >= 0.8 ? 'warn' : ''}`} role="progressbar"
         aria-valuenow={Math.round(ratio * 100)} aria-valuemin={0} aria-valuemax={100}>
      <div style={{ width: `${Math.min(ratio, 1) * 100}%` }} />
    </div>
  )
}

export function Loading() {
  return <p className="muted">Loading…</p>
}
