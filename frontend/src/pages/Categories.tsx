import { useState, type FormEvent } from 'react'
import { api, type Category } from '../api.ts'
import { useLoad } from '../useLoad.ts'

export default function Categories() {
  const categories = useLoad(api.listCategories)
  const [name, setName] = useState('')
  const [error, setError] = useState<string>()

  // run an API call, show its error if it fails, refresh the list if it works
  async function run(action: () => Promise<unknown>) {
    setError(undefined)
    try {
      await action()
      categories.reload()
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    }
  }

  async function add(e: FormEvent) {
    e.preventDefault()
    if (await run(() => api.createCategory(name))) setName('')
  }

  const remove = (c: Category) => run(() => api.deleteCategory(c.id))

  return (
    <>
      <h1>Categories</h1>
      <form onSubmit={add}>
        <fieldset role="group">
          <input aria-label="New category" placeholder="New category" value={name}
                 onChange={(e) => setName(e.target.value)} required maxLength={50} />
          <button>Add</button>
        </fieldset>
      </form>
      {(error ?? categories.error) && <p role="alert" className="error">{error ?? categories.error}</p>}
      {categories.data?.length === 0 && <p>No categories yet.</p>}
      {!!categories.data?.length && (
        <table className="striped">
          <tbody>
            {categories.data.map((c) => (
              <tr key={c.id}>
                <td>{c.name}</td>
                <td>
                  <button className="secondary outline" onClick={() => remove(c)}>Delete</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
