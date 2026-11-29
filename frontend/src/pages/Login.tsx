import { useState, type FormEvent } from 'react'
import { authApi, type Me } from '../api.ts'
import { Icon } from '../components/ui.tsx'

// Password and authenticator code are checked together, and a failure never says which one was wrong.
export default function Login({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState<string>()
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(undefined)
    try {
      onSignedIn(await authApi.login(username, password, code))
    } catch (err) {
      setError((err as Error).message)
      setCode('') // a code is single-use; wait for the next one
      setBusy(false)
    }
  }

  return (
    <div className="login-screen">
      <form className="card login-card form" onSubmit={submit}>
        <div className="login-head">
          <span className="brand-mark big"><Icon name="wallet" size={28} /></span>
          <h1>Welcome back</h1>
          <p className="muted small">Sign in to Expense Tracker</p>
        </div>
        <label className="field">
          Username
          <input value={username} onChange={(e) => setUsername(e.target.value)} required autoFocus
                 autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={64} />
        </label>
        <label className="field">
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required
                 autoComplete="current-password" maxLength={256} />
        </label>
        <label className="field">
          Authenticator code <span className="muted small">(leave empty if you haven't set one up)</span>
          <input className="code-input" value={code} inputMode="numeric" autoComplete="one-time-code"
                 pattern="\d{6}" maxLength={6} placeholder="123456"
                 onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
        </label>
        {error && <p role="alert" className="error small login-error">{error}</p>}
        <button className="btn btn-primary" disabled={busy}>
          <Icon name="lock" size={16} /> {busy ? 'Checking…' : 'Sign in'}
        </button>
      </form>
    </div>
  )
}
