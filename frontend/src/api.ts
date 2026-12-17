// Every call to the FastAPI backend goes through this file, so the rest of the app never builds URLs by hand.

export type Currency = 'USD' | 'IQD'
export const CURRENCIES: Currency[] = ['USD', 'IQD']

export type Expense = {
  id: number
  title: string
  price: number
  category_id: number
  category: string
  spent_on: string // YYYY-MM-DD
  currency: Currency
  iqd_per_usd: number // the rate on the day it was saved
  paid_from: number | null // a savings category it was paid from (counts as spending, taken back out of savings)
  paid_from_name: string | null
}
export type ExpenseInput = Omit<Expense, 'id' | 'category' | 'iqd_per_usd' | 'paid_from_name'>
export type Income = {
  id: number
  title: string
  amount: number
  received_on: string
  currency: Currency
  iqd_per_usd: number
  salary: boolean // starts a new month (cycle) on the day it arrives
}
export type IncomeInput = Omit<Income, 'id' | 'iqd_per_usd'>
export type CategoryKind = 'spending' | 'savings'
export type Category = { id: number; name: string; kind: CategoryKind }
export type Budget = { category_id: number; name: string; monthly_limit: number | null; currency: Currency | null; rollover: boolean }
export type CategoryTotal = {
  category_id: number
  name: string
  kind: CategoryKind
  n: number
  total: number // in the report's currency
  monthly_limit: number | null // includes rolled_over
  rolled_over: number // unspent budget carried in from earlier months
}
// every amount is in the person's main currency
export type MonthlyReport = {
  month: string
  prev_month: string
  next_month: string
  start: string // the month runs from payday (YYYY-MM-DD) ...
  end: string // ... to the day before the next one (expected if it hasn't come yet)
  currency: Currency
  iqd_per_usd: number
  total: number // spent
  prev_total: number
  income: number
  put_aside: number
  carried: number // left over from all earlier months (negative = more went out)
  left: number // carried + income - spent - put aside
  categories: CategoryTotal[]
}
export type Goal = {
  id: number
  name: string
  target: number
  currency: Currency
  category_id: number
  category: string
  saved: number
  created_at: number
}
export type GoalInput = Pick<Goal, 'name' | 'target' | 'currency' | 'category_id'>
export type CurrencySettings = {
  main_currency: Currency
  rate_override: number | null
  live: { rate: number; source: string; as_of: string }
  iqd_per_usd: number
}
// a repeating entry (rent, salary): next_month = the first month not yet added or skipped, due on next_due
export type Recurring = {
  id: number
  kind: 'expense' | 'income'
  title: string
  amount: number
  currency: Currency
  category_id: number | null
  category: string | null
  day: number // 31 = the last day of shorter months
  next_month: string // YYYY-MM
  next_due: string // YYYY-MM-DD
  salary: boolean // income only: each entry it adds starts a new month
}
export type RecurringInput = Omit<Recurring, 'id' | 'category' | 'next_due'>
// every amount in the person's main currency: expected income - assigned to budgets = left to assign
export type Plan = {
  currency: Currency
  expected_income: number
  expected_source: 'repeating' | 'typed'
  repeating_income: number
  assigned: number
  left_to_assign: number // negative = more assigned than expected
}
// over budget / on track to end the month over budget / well above the usual monthly amount (main currency)
export type Alert = {
  category_id: number
  name: string
  kind: 'over' | 'pace' | 'unusual'
  total: number
  limit: number | null
  projected: number | null
  usual: number | null
}
export type Filters = { category?: string; from?: string; to?: string; q?: string; limit?: number }
export type Summary = { count: number; total: number; currency: Currency }
export type Trend = { currency: Currency; points: { month: string; income: number; spent: number }[] }

type ValidationError = { loc?: (string | number)[]; msg: string }

// FastAPI errors look like {"detail": "text"} or, for validation (422), {"detail": [{"loc": [...], "msg": "..."}]}
function errorText(detail: unknown): string | undefined {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return (detail as ValidationError[]).map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join('; ')
}

export class ApiError extends Error {
  status: number
  confirm: boolean // the server wants a fresh authenticator code first (admin actions)
  constructor(status: number, message: string, confirm = false) {
    super(message)
    this.status = status
    this.confirm = confirm
  }
}

// BASE_URL is "/" locally and "/expenses/" on the server (set at build time), so calls go to the right place
const API = `${import.meta.env.BASE_URL}api`

// the server could not be reached at all (no internet, or the tunnel answered "bad gateway")
export class OfflineError extends Error {
  constructor() {
    super("You're offline: this needs internet")
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    method,
    credentials: 'same-origin',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new OfflineError()
  })
  if (res.status === 502 || res.status === 504) throw new OfflineError()
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    // session ended (signed out elsewhere, expired): tell the app to show the sign-in screen
    if (res.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('auth:expired'))
    throw new ApiError(res.status, errorText(data?.detail) ?? `${res.status} ${res.statusText}`,
      res.headers.get('X-Confirm-Required') === '1')
  }
  return (res.status === 204 ? undefined : await res.json()) as T
}

// drop empty filters so the URL stays clean
const query = (filters: Filters) =>
  new URLSearchParams(Object.entries(filters).filter(([, v]) => v).map(([k, v]) => [k, String(v)])).toString()

// a download link for the current list (same filters, no paging); the browser sends the session cookie itself
export const exportUrl = (kind: 'expense' | 'income', filters: Filters) =>
  `${API}/${kind === 'expense' ? 'expenses' : 'incomes'}/export.csv?${query({ ...filters, limit: undefined })}`

export const api = {
  listExpenses: (filters: Filters = {}) => request<Expense[]>('GET', `/expenses?${query(filters)}`),
  expenseSummary: (filters: Filters = {}) => request<Summary>('GET', `/expenses/summary?${query(filters)}`),
  createExpense: (input: ExpenseInput) => request<Expense>('POST', '/expenses', input),
  updateExpense: (id: number, input: ExpenseInput) => request<Expense>('PUT', `/expenses/${id}`, input),
  deleteExpense: (id: number) => request<void>('DELETE', `/expenses/${id}`),

  listIncomes: (filters: Filters = {}) => request<Income[]>('GET', `/incomes?${query(filters)}`),
  incomeSummary: (filters: Filters = {}) => request<Summary>('GET', `/incomes/summary?${query(filters)}`),
  createIncome: (input: IncomeInput) => request<Income>('POST', '/incomes', input),
  updateIncome: (id: number, input: IncomeInput) => request<Income>('PUT', `/incomes/${id}`, input),
  deleteIncome: (id: number) => request<void>('DELETE', `/incomes/${id}`),

  listCategories: () => request<Category[]>('GET', '/categories'),
  createCategory: (name: string, kind: CategoryKind = 'spending') => request<Category>('POST', '/categories', { name, kind }),
  deleteCategory: (id: number) => request<void>('DELETE', `/categories/${id}`),

  listBudgets: () => request<Budget[]>('GET', '/budgets'),
  // rollover left out = keep as it is
  setBudget: (categoryId: number, monthly_limit: number | null, currency: Currency, rollover?: boolean) =>
    request<Budget>('PUT', `/budgets/${categoryId}`, { monthly_limit, currency, rollover }),

  listGoals: () => request<Goal[]>('GET', '/goals'),
  createGoal: (input: GoalInput) => request<Goal>('POST', '/goals', input),
  updateGoal: (id: number, input: GoalInput) => request<Goal>('PUT', `/goals/${id}`, input),
  deleteGoal: (id: number) => request<void>('DELETE', `/goals/${id}`),

  getPlan: () => request<Plan>('GET', '/plan'),
  // null = use the repeating income items again
  setExpectedIncome: (expected_income: number | null, currency?: Currency) =>
    request<Plan>('PUT', '/plan', { expected_income, currency }),

  listRecurring: () => request<Recurring[]>('GET', '/recurring'),
  createRecurring: (input: RecurringInput) => request<Recurring>('POST', '/recurring', input),
  updateRecurring: (id: number, input: RecurringInput) => request<Recurring>('PUT', `/recurring/${id}`, input),
  deleteRecurring: (id: number) => request<void>('DELETE', `/recurring/${id}`),
  // adds the entry for the month shown as due (amount and date may differ from the usual ones)
  addRecurring: (r: Recurring, amount: number, date: string) =>
    request<Recurring>('POST', `/recurring/${r.id}/add`, { month: r.next_month, amount, date }),
  skipRecurring: (r: Recurring) => request<Recurring>('POST', `/recurring/${r.id}/skip`, { month: r.next_month }),

  getCurrency: () => request<CurrencySettings>('GET', '/currency'),
  setCurrency: (main_currency: Currency, rate_override: number | null) =>
    request<CurrencySettings>('PUT', '/currency', { main_currency, rate_override }),

  // month left out = the current one (the server knows when the last payday was)
  trend: (month?: string, months = 6) => request<Trend>('GET', `/reports/trend?${month ? `month=${month}&` : ''}months=${months}`),

  alerts: (month?: string) => request<{ currency: Currency; alerts: Alert[] }>('GET', `/reports/alerts${month ? `?month=${month}` : ''}`),

  monthlyReport: (month?: string) =>
    request<MonthlyReport>('GET', `/reports/monthly${month ? `?month=${month}` : ''}`),
}

export type AuthEvent = { at: number; event: string; ip: string | null; user_agent: string | null }

export type Me = { username: string; is_admin: boolean; totp_enabled: boolean; main_currency: Currency }
export type User = Omit<Me, 'main_currency'> & { id: number; created_at: number }

const orNull = (code: string) => code || null // an empty code box means "no code"

export const authApi = {
  me: () => request<Me>('GET', '/auth/me'),
  login: (username: string, password: string, code: string) =>
    request<Me>('POST', '/auth/login', { username, password, code: orNull(code) }),
  logout: () => request<void>('POST', '/auth/logout'),
  logoutAll: () => request<void>('POST', '/auth/logout-all'),
  changePassword: (current_password: string, new_password: string, code: string) =>
    request<void>('POST', '/auth/password', { current_password, new_password, code: orNull(code) }),
  activity: () => request<AuthEvent[]>('GET', '/auth/activity'),
  setup2fa: () => request<{ secret: string; uri: string; qr: string }>('POST', '/auth/2fa/setup'),
  enable2fa: (code: string) => request<void>('POST', '/auth/2fa/enable', { code }),
  disable2fa: (password: string, code: string) => request<void>('POST', '/auth/2fa/disable', { password, code: orNull(code) }),
  confirm: (code: string) => request<void>('POST', '/auth/confirm', { code }),
}

// Admin actions need a fresh authenticator code every few minutes: if the server asks, get one, confirm, retry once.
async function withConfirm<T>(action: () => Promise<T>): Promise<T> {
  try {
    return await action()
  } catch (err) {
    if (!(err instanceof ApiError) || !err.confirm) throw err
    const code = prompt('Confirm with a code from your authenticator app')?.replace(/\D/g, '')
    if (!code) throw new ApiError(403, 'Not confirmed')
    await authApi.confirm(code)
    return action()
  }
}

// admin only
export const usersApi = {
  list: () => request<User[]>('GET', '/users'),
  create: (username: string, password: string) => withConfirm(() => request<User>('POST', '/users', { username, password })),
  resetPassword: (id: number, password: string) =>
    withConfirm(() => request<void>('POST', `/users/${id}/password`, { password })),
  reset2fa: (id: number) => withConfirm(() => request<void>('POST', `/users/${id}/reset-2fa`)),
  remove: (id: number) => withConfirm(() => request<void>('DELETE', `/users/${id}`)),
}

// the admin's key for the Claude app's read-only connector at /mcp (the key itself is only ever shown once)
export type ConnectorStatus = { path: string; key: { created_at: number; last_used: number | null } | null }
export const connectorApi = {
  status: () => request<ConnectorStatus>('GET', '/connector'),
  newKey: () => withConfirm(() => request<{ key: string }>('POST', '/connector')),
  revoke: () => request<void>('DELETE', '/connector'),
}

// One shape for both expenses and income, so lists and forms are written once.
export type Entry = {
  kind: 'expense' | 'income'
  id: number
  title: string
  amount: number
  date: string
  currency: Currency
  rate: number // IQD per USD on the day it was saved
  category_id?: number
  category?: string
  paid_from?: number | null
  paid_from_name?: string | null
  salary?: boolean
  pending?: boolean // added offline, not sent yet
}
export type EntryInput = {
  title: string
  amount: number
  date: string
  currency: Currency
  category_id?: number
  paid_from?: number | null
  salary?: boolean
}

export const fromExpense = (e: Expense): Entry => ({
  kind: 'expense', id: e.id, title: e.title, amount: e.price, date: e.spent_on, currency: e.currency, rate: e.iqd_per_usd,
  category_id: e.category_id, category: e.category, paid_from: e.paid_from, paid_from_name: e.paid_from_name,
})
export const fromIncome = (i: Income): Entry => ({
  kind: 'income', id: i.id, title: i.title, amount: i.amount, date: i.received_on, currency: i.currency, rate: i.iqd_per_usd,
  salary: i.salary,
})

export const toExpenseInput = (x: EntryInput): ExpenseInput => ({
  title: x.title, price: x.amount, spent_on: x.date, currency: x.currency, category_id: x.category_id!, paid_from: x.paid_from ?? null,
})

export const toIncomeInput = (x: EntryInput): IncomeInput => ({
  title: x.title, amount: x.amount, received_on: x.date, currency: x.currency, salary: x.salary ?? false,
})

export const entryApi = {
  expense: {
    list: async (f: Filters) => (await api.listExpenses(f)).map(fromExpense),
    summary: api.expenseSummary,
    create: (x: EntryInput) => api.createExpense(toExpenseInput(x)),
    update: (id: number, x: EntryInput) => api.updateExpense(id, toExpenseInput(x)),
    remove: api.deleteExpense,
  },
  income: {
    list: async (f: Filters) => (await api.listIncomes(f)).map(fromIncome),
    summary: api.incomeSummary,
    create: (x: EntryInput) => api.createIncome(toIncomeInput(x)),
    update: (id: number, x: EntryInput) => api.updateIncome(id, toIncomeInput(x)),
    remove: api.deleteIncome,
  },
}

// ---------- formatting ----------

// "$1,234.50" and "IQD 25,000" (dinars are used without fractions)
const FORMATS: Record<Currency, Intl.NumberFormat> = {
  USD: new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }),
  IQD: new Intl.NumberFormat('en-US', { style: 'currency', currency: 'IQD', minimumFractionDigits: 0, maximumFractionDigits: 0 }),
}
export const money = (n: number, currency: Currency = 'USD') => FORMATS[currency].format(n)

// "1,513.94" (a rate, at most 2 decimals)
export const rateLabel = (rate: number) => rate.toLocaleString('en-US', { maximumFractionDigits: 2 })

// same maths as the server's rates.convert
export const convert = (amount: number, from: Currency, to: Currency, iqdPerUsd: number) =>
  from === to ? amount : to === 'USD' ? amount / iqdPerUsd : amount * iqdPerUsd

// today as YYYY-MM-DD on this device's calendar (toISOString would give the UTC date: yesterday before 3 am in Iraq)
export const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

// "2026-11" -> "November 2026"
export const monthLabel = (month: string, style: 'long' | 'short' = 'long') =>
  new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)) - 1).toLocaleString('en-US', {
    month: style,
    ...(style === 'long' ? { year: 'numeric' } : {}),
  })

// "2026-11-05" -> "Nov 5, 2026"
export const dayLabel = (day: string) =>
  new Date(`${day}T00:00`).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })

// shiftMonth("2026-01", -1) === "2025-12"
export function shiftMonth(month: string, n: number): string {
  const index = Number(month.slice(0, 4)) * 12 + Number(month.slice(5, 7)) - 1 + n
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}`
}

// first and last day of a month as filter values ("-31" is fine: dates compare as text)
// "Dec 16 – Jan 15": a month that runs from payday to payday
export const cycleLabel = (start: string, end: string) =>
  [start, end].map((d) => new Date(`${d}T00:00`).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })).join(' – ')

// the same category always gets the same colour, in the list, the donut and the budgets
const PALETTE = ['#c6f432', '#7dd3fc', '#c084fc', '#fb923c', '#f472b6', '#facc15', '#34d399', '#818cf8', '#f87171', '#a3a3a3']
export const categoryColor = (id: number) => PALETTE[(id - 1) % PALETTE.length]
