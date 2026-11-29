// Every call to the FastAPI backend goes through this file, so the rest of the app never builds URLs by hand.

export type Expense = {
  id: number
  title: string
  price: number
  category_id: number
  category: string
  spent_on: string // YYYY-MM-DD
}
export type ExpenseInput = Omit<Expense, 'id' | 'category'>
export type Income = { id: number; title: string; amount: number; received_on: string }
export type IncomeInput = Omit<Income, 'id'>
export type Category = { id: number; name: string }
export type Budget = { category_id: number; name: string; monthly_limit: number | null }
export type CategoryTotal = {
  category_id: number
  name: string
  n: number
  total: number
  monthly_limit: number | null
}
export type MonthlyReport = {
  month: string
  prev_month: string
  next_month: string
  total: number // spent
  prev_total: number
  income: number
  saved: number
  categories: CategoryTotal[]
}
export type Filters = { category?: string; from?: string; to?: string; q?: string }

type ValidationError = { loc?: (string | number)[]; msg: string }

// FastAPI errors look like {"detail": "text"} or, for validation (422), {"detail": [{"loc": [...], "msg": "..."}]}
function errorText(detail: unknown): string | undefined {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return (detail as ValidationError[]).map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join('; ')
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// BASE_URL is "/" locally and "/expenses/" on the server (set at build time), so calls go to the right place
const API = `${import.meta.env.BASE_URL}api`

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    method,
    credentials: 'same-origin',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    // session ended (signed out elsewhere, expired): tell the app to show the sign-in screen
    if (res.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('auth:expired'))
    throw new ApiError(res.status, errorText(data?.detail) ?? `${res.status} ${res.statusText}`)
  }
  return (res.status === 204 ? undefined : await res.json()) as T
}

// drop empty filters so the URL stays clean
const query = (filters: Filters) =>
  new URLSearchParams(Object.entries(filters).filter(([, v]) => v) as [string, string][]).toString()

export const api = {
  listExpenses: (filters: Filters = {}) => request<Expense[]>('GET', `/expenses?${query(filters)}`),
  createExpense: (input: ExpenseInput) => request<Expense>('POST', '/expenses', input),
  updateExpense: (id: number, input: ExpenseInput) => request<Expense>('PUT', `/expenses/${id}`, input),
  deleteExpense: (id: number) => request<void>('DELETE', `/expenses/${id}`),

  listIncomes: (filters: Filters = {}) => request<Income[]>('GET', `/incomes?${query(filters)}`),
  createIncome: (input: IncomeInput) => request<Income>('POST', '/incomes', input),
  updateIncome: (id: number, input: IncomeInput) => request<Income>('PUT', `/incomes/${id}`, input),
  deleteIncome: (id: number) => request<void>('DELETE', `/incomes/${id}`),

  listCategories: () => request<Category[]>('GET', '/categories'),
  createCategory: (name: string) => request<Category>('POST', '/categories', { name }),
  deleteCategory: (id: number) => request<void>('DELETE', `/categories/${id}`),

  listBudgets: () => request<Budget[]>('GET', '/budgets'),
  setBudget: (categoryId: number, monthly_limit: number | null) =>
    request<Budget>('PUT', `/budgets/${categoryId}`, { monthly_limit }),

  monthlyReport: (month?: string) =>
    request<MonthlyReport>('GET', `/reports/monthly${month ? `?month=${month}` : ''}`),
}

export type AuthEvent = { at: number; event: string; ip: string | null; user_agent: string | null }

export type Me = { username: string; is_admin: boolean; totp_enabled: boolean }
export type User = Me & { id: number; created_at: number }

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
}

// admin only
export const usersApi = {
  list: () => request<User[]>('GET', '/users'),
  create: (username: string, password: string) => request<User>('POST', '/users', { username, password }),
  resetPassword: (id: number, password: string) => request<void>('POST', `/users/${id}/password`, { password }),
  reset2fa: (id: number) => request<void>('POST', `/users/${id}/reset-2fa`),
  remove: (id: number) => request<void>('DELETE', `/users/${id}`),
}

// One shape for both expenses and income, so lists and forms are written once.
export type Entry = {
  kind: 'expense' | 'income'
  id: number
  title: string
  amount: number
  date: string
  category_id?: number
  category?: string
}
export type EntryInput = { title: string; amount: number; date: string; category_id?: number }

export const fromExpense = (e: Expense): Entry => ({
  kind: 'expense', id: e.id, title: e.title, amount: e.price, date: e.spent_on,
  category_id: e.category_id, category: e.category,
})
export const fromIncome = (i: Income): Entry => ({
  kind: 'income', id: i.id, title: i.title, amount: i.amount, date: i.received_on,
})

export const entryApi = {
  expense: {
    list: async (f: Filters) => (await api.listExpenses(f)).map(fromExpense),
    create: (x: EntryInput) => api.createExpense({ title: x.title, price: x.amount, spent_on: x.date, category_id: x.category_id! }),
    update: (id: number, x: EntryInput) =>
      api.updateExpense(id, { title: x.title, price: x.amount, spent_on: x.date, category_id: x.category_id! }),
    remove: api.deleteExpense,
  },
  income: {
    list: async (f: Filters) => (await api.listIncomes(f)).map(fromIncome),
    create: (x: EntryInput) => api.createIncome({ title: x.title, amount: x.amount, received_on: x.date }),
    update: (id: number, x: EntryInput) => api.updateIncome(id, { title: x.title, amount: x.amount, received_on: x.date }),
    remove: api.deleteIncome,
  },
}

// ---------- formatting ----------

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
export const money = (n: number) => usd.format(n)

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
export const monthRange = (month: string) => ({ from: `${month}-01`, to: `${month}-31` })

// the same category always gets the same colour, in the list, the donut and the budgets
const PALETTE = ['#c6f432', '#7dd3fc', '#c084fc', '#fb923c', '#f472b6', '#facc15', '#34d399', '#818cf8', '#f87171', '#a3a3a3']
export const categoryColor = (id: number) => PALETTE[(id - 1) % PALETTE.length]
