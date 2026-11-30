import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { money, monthLabel, type Currency } from '../api.ts'

// People who turn on "reduce motion" in their system settings get no animations.
export const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches
export const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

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
  check: 'M5 12l5 5L20 7',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
  lock: 'M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4',
  logout: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10',
  wallet: 'M3 7a2 2 0 0 1 2-2h13v4M3 7v10a2 2 0 0 0 2 2h15V9H5a2 2 0 0 1-2-2zM16 14h.01',
  flag: 'M5 21V4h11l-1.5 4L16 12H5',
  alert: 'M12 3 2 20h20zM12 10v4M12 17h.01',
  repeat: 'M17 2l4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 0 1-3 3H3',
  piggy: 'M5 11a7 6 0 0 1 12-3h2v3l2 1v3h-2l-2 3v2h-3v-1.5H9V20H6v-2.5A6 6 0 0 1 5 11zM15 10h.01',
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

// ---------- numbers that count up to their value (and from old to new when it changes) ----------

export function useCountUp(target: number, duration = 800) {
  const [shown, setShown] = useState(() => (reducedMotion() ? target : 0))
  const current = useRef(shown)
  useEffect(() => {
    if (reducedMotion()) {
      current.current = target
      setShown(target)
      return
    }
    const begin = current.current
    const start = performance.now()
    let frame = 0
    const tick = (now: number) => {
      const t = Math.min((now - start) / duration, 1)
      current.current = begin + (target - begin) * (1 - (1 - t) ** 3) // ease-out: fast start, gentle stop
      setShown(current.current)
      if (t < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [target, duration])
  return shown
}

// "$1,234" with the cents dimmed, or "IQD 25,000"; counts up when it appears or changes
export function Money({ value, currency = 'USD', className }: { value: number; currency?: Currency; className?: string }) {
  const [whole, cents] = money(useCountUp(value), currency).split('.')
  return (
    <span className={className} aria-label={money(value, currency)}>
      {whole}
      {cents && <span className="cents">.{cents}</span>}
    </span>
  )
}

// two-option switch, e.g. USD | IQD
export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T
  options: readonly T[]
  onChange: (v: T) => void
  label: string
}) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button type="button" key={o} role="radio" aria-checked={o === value} className={o === value ? 'active' : ''}
                onClick={() => onChange(o)}>
          {o}
        </button>
      ))}
    </div>
  )
}

// ---------- month switcher: ← November 2026 → ----------

export function MonthSwitch({ month, prev, next, to }: { month: string; prev: string; next: string; to: string }) {
  return (
    <div className="month-switch">
      <Link className="icon-btn" to={`${to}?month=${prev}`} aria-label="Previous month"><Icon name="left" /></Link>
      <span key={month} className="month-label">{monthLabel(month)}</span>
      <Link className="icon-btn" to={`${to}?month=${next}`} aria-label="Next month"><Icon name="right" /></Link>
    </div>
  )
}

// ---------- modal: the browser's own <dialog> (focus and Esc handled), with an open and a close animation ----------

const CLOSE_MS = 180

export function Modal({ open, title, onClose, children }: {
  open: boolean
  title: string
  onClose: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [shown, setShown] = useState(open) // keeps the content on screen while the close animation plays

  useEffect(() => {
    const dialog = ref.current!
    if (open) {
      setShown(true)
      if (!dialog.open) dialog.showModal()
    } else if (dialog.open) {
      dialog.classList.add('closing')
      const timer = setTimeout(() => {
        dialog.classList.remove('closing')
        dialog.close()
        setShown(false)
      }, reducedMotion() ? 0 : CLOSE_MS)
      return () => clearTimeout(timer)
    }
  }, [open])

  return (
    // Esc fires "cancel": stop the instant close and run our animated one instead
    <dialog ref={ref} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose() }}>
      <div className="card-head">
        <h2>{title}</h2>
        <button className="icon-btn" onClick={onClose} aria-label="Close"><Icon name="x" /></button>
      </div>
      {shown && children}
    </dialog>
  )
}

// ---------- budget progress bar: grows in; lime, amber from 80%, red when over ----------

export function Progress({ spent, limit, goal = false }: { spent: number; limit: number; goal?: boolean }) {
  const ratio = spent / limit
  const tone = goal ? '' : ratio > 1 ? 'over' : ratio >= 0.8 ? 'warn' : '' // for a goal, more is good
  return (
    <div className={`progress ${tone}`} role="progressbar"
         aria-valuenow={Math.round(ratio * 100)} aria-valuemin={0} aria-valuemax={100}>
      <div style={{ width: `${Math.min(ratio, 1) * 100}%` }} />
    </div>
  )
}

// shimmering placeholder lines while data loads
export function Loading({ lines = 3 }: { lines?: number }) {
  return (
    <div className="stack" role="status" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className="skeleton" style={{ width: `${[70, 95, 80, 60][i % 4]}%` }} />
      ))}
    </div>
  )
}

// ---------- toasts: short "Expense added" messages that slide in and out ----------

type Toast = { id: number; text: string; leaving?: boolean }
const ToastContext = createContext<(text: string) => void>(() => {})
export const useToast = () => useContext(ToastContext)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const push = useCallback((text: string) => {
    const id = Date.now() + Math.random()
    setToasts((all) => [...all, { id, text }])
    setTimeout(() => setToasts((all) => all.map((t) => (t.id === id ? { ...t, leaving: true } : t))), 2400)
    setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), 2700)
  }, [])
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.leaving ? 'leaving' : ''}`}>
            <Icon name="check" size={16} />
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

// ---------- intro: logo and name, then a curtain lifts to reveal the app (once per browser session) ----------

export function Intro({ onDone }: { onDone: () => void }) {
  const [phase, setPhase] = useState<'show' | 'leave' | 'done'>(() =>
    sessionStorage.getItem('intro-seen') || reducedMotion() ? 'done' : 'show',
  )

  useEffect(() => {
    if (phase === 'show') {
      sessionStorage.setItem('intro-seen', '1')
      const timer = setTimeout(() => setPhase('leave'), 1400)
      return () => clearTimeout(timer)
    }
    if (phase === 'leave') {
      onDone() // start the page animations under the lifting curtain
      const timer = setTimeout(() => setPhase('done'), 700)
      return () => clearTimeout(timer)
    }
    onDone()
  }, [phase, onDone])

  if (phase === 'done') return null
  return (
    <div className={`intro ${phase === 'leave' ? 'leave' : ''}`} onClick={() => setPhase('leave')} aria-hidden="true">
      <div className="intro-mark"><Icon name="wallet" size={40} /></div>
      <div className="intro-title">Expense Tracker</div>
      <div className="intro-sub">Know where your money goes</div>
    </div>
  )
}
