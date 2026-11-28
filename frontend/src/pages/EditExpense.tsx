import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api.ts'
import ExpenseForm from '../ExpenseForm.tsx'
import { useLoad } from '../useLoad.ts'

export default function EditExpense() {
  const id = Number(useParams().id)
  const navigate = useNavigate()
  const expense = useLoad(() => api.getExpense(id), [id])
  const categories = useLoad(api.listCategories)

  const error = expense.error ?? categories.error
  if (error) {
    return (
      <>
        <h1>Edit expense</h1>
        <p role="alert" className="error">{error}</p>
        <Link to="/expenses">Back to expenses</Link>
      </>
    )
  }
  if (!expense.data || !categories.data) return <p aria-busy="true">Loading…</p>

  return (
    <>
      <h1>Edit expense</h1>
      <ExpenseForm
        categories={categories.data}
        initial={expense.data}
        submitLabel="Save"
        onSubmit={async (input) => {
          await api.updateExpense(id, input)
          navigate('/expenses')
        }}
      />
      <Link to="/expenses">Cancel</Link>
    </>
  )
}
