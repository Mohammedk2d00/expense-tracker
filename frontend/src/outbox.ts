// Offline adds. An expense or income added without internet waits here (localStorage, per person) and is sent when
// the connection is back; it is deleted the moment the server accepts it. Nothing else about money is kept on the
// device: only the person's name/currency and category names, so the app and the add form open while offline.
import { useSyncExternalStore } from 'react'
import {
  api, ApiError, convert, OfflineError, toExpenseInput, toIncomeInput, type Category, type Entry, type EntryInput, type Me, type MonthlyReport,
} from './api.ts'

export type Pending = {
  kind: 'expense' | 'income'
  input: EntryInput
  tempId: number
  category?: string // name, for the list
  savings?: boolean // a savings category: counts as put aside, not spent
  paidFromName?: string
}
type Basics = { me: Me; categories: Category[] }

const BASICS = 'offline-basics' // the last person signed in on this device
let owner = ''
let items: Pending[] = []
const listeners = new Set<() => void>()
const outboxKey = (username: string) => `outbox:${username}`
const notify = () => listeners.forEach((l) => l())

function save() {
  localStorage.setItem(outboxKey(owner), JSON.stringify(items))
  notify()
}

// the signed-in person changed: show only their queue
export function setOwner(username: string) {
  owner = username
  items = JSON.parse(localStorage.getItem(outboxKey(username)) ?? '[]') as Pending[]
  notify()
}

export const usePending = () =>
  useSyncExternalStore((l) => (listeners.add(l), () => listeners.delete(l)), () => items)

export function queue(kind: Pending['kind'], input: EntryInput, categories: Category[] = []) {
  const category = categories.find((c) => c.id === input.category_id)
  const paidFrom = categories.find((c) => c.id === input.paid_from)
  items = [...items, {
    kind, input, tempId: Date.now(), category: category?.name, savings: category?.kind === 'savings', paidFromName: paidFrom?.name,
  }]
  save()
}

export function rememberBasics(me: Me, categories?: Category[]) {
  const old = lastBasics()
  const keep = old?.me.username === me.username ? old.categories : []
  localStorage.setItem(BASICS, JSON.stringify({ me, categories: categories ?? keep }))
}
export function lastBasics(): Basics | null {
  return JSON.parse(localStorage.getItem(BASICS) ?? 'null') as Basics | null
}

// explicit sign-out: nothing of this person stays on the device
export function forget(username: string) {
  localStorage.removeItem(outboxKey(username))
  if (lastBasics()?.me.username === username) localStorage.removeItem(BASICS)
  if (owner === username) setOwner(username)
}

// Sends the queue in order. Stops at the first network error (try again later) or 401 (sign in, then it continues).
// Any other refusal (e.g. the category was deleted meanwhile) drops that entry and reports it.
let flushing = false
export async function flush(onDropped: (p: Pending, reason: string) => void): Promise<number> {
  if (flushing || !items.length) return 0
  flushing = true
  let sent = 0
  try {
    while (items.length) {
      const p = items[0]
      const x = p.input
      try {
        if (p.kind === 'expense') {
          await api.createExpense(toExpenseInput(x))
        } else {
          await api.createIncome(toIncomeInput(x))
        }
        sent++
      } catch (err) {
        if (err instanceof OfflineError || (err instanceof ApiError && err.status === 401)) break
        onDropped(p, (err as Error).message)
      }
      items = items.filter((i) => i.tempId !== p.tempId)
      save()
    }
  } finally {
    flushing = false
  }
  return sent
}

export const toEntry = (p: Pending): Entry => ({
  kind: p.kind, id: -p.tempId, title: p.input.title, amount: p.input.amount, date: p.input.date,
  currency: p.input.currency, rate: 0, category_id: p.input.category_id, category: p.category,
  paid_from: p.input.paid_from, paid_from_name: p.paidFromName, pending: true,
})

// the monthly report as if the queued entries were already saved (amounts at the report's rate)
export function withPending(r: MonthlyReport, pending: Pending[]): MonthlyReport {
  let income = 0, spent = 0, aside = 0, carried = 0
  for (const p of pending) {
    const amount = convert(p.input.amount, p.input.currency, r.currency, r.iqd_per_usd)
    // shortcut: a salary added offline doesn't move the month's start until it syncs; fine for a few hours offline
    const day = p.input.date
    const fromSavings = p.input.paid_from != null // spending, but that money left Left when it was put aside
    if (day < r.start) carried += p.kind === 'income' ? amount : fromSavings ? 0 : -amount
    else if (day > r.end) continue
    else if (p.kind === 'income') income += amount
    else if (p.savings) aside += amount
    else {
      spent += amount
      if (fromSavings) aside -= amount
    }
  }
  return {
    ...r, income: r.income + income, total: r.total + spent, put_aside: r.put_aside + aside, carried: r.carried + carried,
    left: r.left + carried + income - spent - aside,
  }
}
