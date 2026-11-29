import { useState, type FormEvent } from 'react'
import { authApi } from '../api.ts'
import { Icon, Loading, useToast } from '../components/ui.tsx'
import { useLoad } from '../useLoad.ts'

const EVENT_LABELS: Record<string, string> = {
  sign_in: 'Signed in',
  sign_in_failed: 'Failed sign-in',
  password_changed: 'Password changed',
  password_change_failed: 'Failed password change',
  signed_out_everywhere: 'Signed out everywhere',
  account_created: 'Account created',
  password_reset: 'Password reset on server',
  '2fa_reset': 'Authenticator reset on server',
}

// short "Chrome on Android" style label from the browser's user-agent text
function device(ua: string | null) {
  if (!ua) return ''
  const browser = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : 'Browser'
  const os = /Android/.test(ua) ? 'Android' : /iPhone|iPad/.test(ua) ? 'iOS' : /Windows/.test(ua) ? 'Windows' : /Mac OS/.test(ua) ? 'macOS' : /Linux/.test(ua) ? 'Linux' : ''
  return os ? `${browser} on ${os}` : browser
}

export default function Settings({ username, onSignedOut }: { username: string; onSignedOut: () => void }) {
  const activity = useLoad(authApi.activity)
  const toast = useToast()

  async function signOut(everywhere: boolean) {
    if (everywhere && !confirm('Sign out on every device, including this one?')) return
    await (everywhere ? authApi.logoutAll() : authApi.logout()).catch(() => undefined)
    onSignedOut()
  }

  return (
    <div className="stack">
      <div className="page-head"><h1>Settings</h1></div>
      <div className="grid dash">
        <section className="card span-5 stack">
          <div className="row">
            <span className="tx-icon" style={{ background: '#c6f43222', color: '#c6f432' }}><Icon name="user" /></span>
            <div>
              <h2>{username}</h2>
              <span className="muted small">Owner · password + authenticator app</span>
            </div>
          </div>
          <button className="btn" onClick={() => signOut(false)}><Icon name="logout" size={16} /> Sign out</button>
          <button className="btn danger-btn" onClick={() => signOut(true)}>Sign out on all devices</button>
          <p className="muted small" style={{ margin: 0 }}>
            Sessions end after a day without use, and after a week at most.
          </p>
        </section>
        <section className="card span-7">
          <div className="card-head"><h2>Change password</h2></div>
          <ChangePassword onDone={() => { toast('Password changed'); activity.reload() }} />
        </section>
        <section className="card" style={{ gridColumn: '1 / -1' }}>
          <div className="card-head"><h2>Recent sign-in activity</h2></div>
          {!activity.data ? (
            <Loading />
          ) : (
            <div className="tx-list">
              {activity.data.map((e, i) => {
                const bad = e.event.endsWith('_failed')
                return (
                  <div className="tx activity" key={i}>
                    <span className="dot" style={{ background: bad ? 'var(--danger)' : 'var(--accent)' }} />
                    <div style={{ minWidth: 0 }}>
                      <div className={`tx-title ${bad ? 'negative' : ''}`}>{EVENT_LABELS[e.event] ?? e.event}</div>
                      <div className="muted small">{[device(e.user_agent), e.ip].filter(Boolean).join(' · ')}</div>
                    </div>
                    <span className="muted small">{new Date(e.at * 1000).toLocaleString()}</span>
                  </div>
                )
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

function ChangePassword({ onDone }: { onDone: () => void }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [repeat, setRepeat] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState<string>()

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(undefined)
    if (next !== repeat) return setError("The new passwords don't match.")
    try {
      await authApi.changePassword(current, next, code)
      setCurrent(''); setNext(''); setRepeat(''); setCode('')
      onDone()
    } catch (err) {
      setError((err as Error).message)
      setCode('')
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      <label className="field">
        Current password
        <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} required autoComplete="current-password" />
      </label>
      <div className="form-row">
        <label className="field">
          New password (12+ characters)
          <input type="password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={12} maxLength={256}
                 autoComplete="new-password" />
        </label>
        <label className="field">
          New password again
          <input type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} required autoComplete="new-password" />
        </label>
      </div>
      <label className="field">
        Authenticator code
        <input className="code-input" value={code} required inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}"
               maxLength={6} placeholder="123456" onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
      </label>
      {error && <p role="alert" className="error small">{error}</p>}
      <button className="btn btn-primary">Change password</button>
      <span className="muted small">Every other device will be signed out.</span>
    </form>
  )
}
