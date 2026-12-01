import { useEffect, useState, useSyncExternalStore } from 'react'
import { OfflineError } from './api.ts'

// The last answer of every load, kept in memory while the app is open. Going back to a page shows it straight away
// (no loading placeholders, no waiting for the network) and quietly asks the server again to bring it up to date.
// Cleared on every sign-in and sign-out, so one person's data is never shown to the next.
const cache = new Map<string, unknown>()
export const clearLoadCache = () => cache.clear()

// bumping this makes every page on screen load again (e.g. after offline entries were sent)
let generation = 0
const listeners = new Set<() => void>()
export function reloadAll() {
  generation++
  listeners.forEach((l) => l())
}

// Loads data when the page opens, again when deps change, and when reload() is called.
// Ignores answers that arrive after the page moved on, so a slow old request can't overwrite a newer one.
// deps must hold everything the loader reads (as for useEffect): together with the loader's code they name the
// cached answer.
export function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const key = load.toString() + JSON.stringify(deps)
  const [data, setData] = useState<T | undefined>(() => cache.get(key) as T | undefined)
  const [error, setError] = useState<string>()
  const [version, setVersion] = useState(0)
  const gen = useSyncExternalStore((l) => (listeners.add(l), () => listeners.delete(l)), () => generation)

  useEffect(() => {
    let current = true
    if (cache.has(key)) setData(cache.get(key) as T) // e.g. back to a month already seen
    load().then(
      (result) => {
        cache.set(key, result)
        if (current) {
          setData(result)
          setError(undefined)
        }
      },
      (e: Error) => {
        // offline with an answer already on screen: keep showing it rather than an error
        if (current && !(e instanceof OfflineError && cache.has(key))) setError(e.message)
      },
    )
    return () => {
      current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, version, gen])

  return { data, error, reload: () => setVersion((v) => v + 1) }
}
