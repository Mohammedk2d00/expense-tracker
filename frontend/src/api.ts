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
export type Category = { id: number; name: string }
export type Budget = { category_id: number; name: string; monthly_limit: number | null }
export type CategoryTotal = { name: string; n: number; total: number; monthly_limit: number | null }
export type MonthlyReport = {
  month: string
  prev_month: string
  next_month: string
  total: number
  categories: CategoryTotal[]
}
export type ExpenseFilters = { category?: string; from?: string; to?: string; q?: string }

type ValidationError = { loc?: (string | number)[]; msg: string }

// FastAPI errors look like {"detail": "text"} or, for validation (422), {"detail": [{"loc": [...], "msg": "..."}]}
function errorText(detail: unknown): string | undefined {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return (detail as ValidationError[]).map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join('; ')
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    throw new Error(errorText(data?.detail) ?? `${res.status} ${res.statusText}`)
  }
  return (res.status === 204 ? undefined : await res.json()) as T
}

export const api = {
  listExpenses: (filters: ExpenseFilters) =>
    request<Expense[]>('GET', `/expenses?${new URLSearchParams(filters)}`),
  getExpense: (id: number) => request<Expense>('GET', `/expenses/${id}`),
  createExpense: (input: ExpenseInput) => request<Expense>('POST', '/expenses', input),
  updateExpense: (id: number, input: ExpenseInput) => request<Expense>('PUT', `/expenses/${id}`, input),
  deleteExpense: (id: number) => request<void>('DELETE', `/expenses/${id}`),

  listCategories: () => request<Category[]>('GET', '/categories'),
  createCategory: (name: string) => request<Category>('POST', '/categories', { name }),
  deleteCategory: (id: number) => request<void>('DELETE', `/categories/${id}`),

  listBudgets: () => request<Budget[]>('GET', '/budgets'),
  setBudget: (categoryId: number, monthly_limit: number | null) =>
    request<Budget>('PUT', `/budgets/${categoryId}`, { monthly_limit }),

  monthlyReport: (month?: string) =>
    request<MonthlyReport>('GET', `/reports/monthly${month ? `?month=${month}` : ''}`),
}

export const money = (n: number) => `$${n.toFixed(2)}`

// shiftMonth("2026-01", -1) === "2025-12"
export function shiftMonth(month: string, n: number): string {
  const index = Number(month.slice(0, 4)) * 12 + Number(month.slice(5, 7)) - 1 + n
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}`
}
