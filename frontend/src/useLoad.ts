import { useEffect, useState } from 'react'

// Loads data when the page opens, again when deps change, and when reload() is called.
// Ignores answers that arrive after the page moved on, so a slow old request can't overwrite a newer one.
export function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<string>()
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let current = true
    load().then(
      (result) => {
        if (current) {
          setData(result)
          setError(undefined)
        }
      },
      (e: Error) => {
        if (current) setError(e.message)
      },
    )
    return () => {
      current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, version])

  return { data, error, reload: () => setVersion((v) => v + 1) }
}
