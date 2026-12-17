import { useState, type FormEvent } from 'react'
import { api, authApi, connectorApi, CURRENCIES, rateLabel, usersApi, type Currency, type Me, type User } from '../api.ts'
import { Icon, Loading, Segmented, useToast } from '../components/ui.tsx'
import { forget, usePending } from '../outbox.ts'
import { useLoad } from '../useLoad.ts'

const EVENT_LABELS: Record<string, string> = {
  sign_in: 'Signed in',
  sign_in_failed: 'Failed sign-in',
  password_changed: 'Password changed',
  password_change_failed: 'Failed password change',
  signed_out_everywhere: 'Signed out everywhere',
  account_created: 'Account created',
  password_reset: 'Password reset on server',
  password_reset_by_admin: 'Password reset by the admin',
  '2fa_reset': 'Authenticator reset on server',
  '2fa_reset_by_admin': 'Two-factor turned off by the admin',
  '2fa_enabled': 'Two-factor sign-in turned on',
  '2fa_disabled': 'Two-factor sign-in turned off',
  '2fa_disable_failed': 'Failed attempt to turn off two-factor',
  connector_key_created: 'New Claude connector key',
  connector_key_revoked: 'Claude connector key revoked',
}

const eventLabel = (event: string) => {
  const [kind, name] = event.split(':')
  if (kind === 'created_user') return `Created account "${name}"`
  if (kind === 'deleted_user') return `Deleted account "${name}"`
  return EVENT_LABELS[event] ?? event
}

// short "Chrome on Android" style label from the browser's user-agent text
function device(ua: string | null) {
  if (!ua) return ''
  const browser = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : 'Browser'
  const os = /Android/.test(ua) ? 'Android' : /iPhone|iPad/.test(ua) ? 'iOS' : /Windows/.test(ua) ? 'Windows' : /Mac OS/.test(ua) ? 'macOS' : /Linux/.test(ua) ? 'Linux' : ''
  return os ? `${browser} on ${os}` : browser
}

// 6-digit code box used in several forms
function CodeField({ value, onChange, label = 'Authenticator code' }: { value: string; onChange: (v: string) => void; label?: string }) {
  return (
    <label className="field">
      {label}
      <input className="code-input" value={value} required inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}"
             maxLength={6} placeholder="123456" onChange={(e) => onChange(e.target.value.replace(/\D/g, ''))} />
    </label>
  )
}

export default function Settings({ me, onChange, onSignedOut }: {
  me: Me
  onChange: (me: Me) => void
  onSignedOut: () => void
}) {
  const activity = useLoad(authApi.activity)
  const toast = useToast()
  const refreshMe = async () => onChange(await authApi.me())

  const pending = usePending().length

  async function signOut(everywhere: boolean) {
    if (everywhere && !confirm('Sign out on every device, including this one?')) return
    if (pending && !confirm(`${pending} ${pending === 1 ? 'entry was' : 'entries were'} added offline and not sent yet. Signing out deletes ${pending === 1 ? 'it' : 'them'}. Sign out anyway?`)) return
    await (everywhere ? authApi.logoutAll() : authApi.logout()).catch(() => undefined)
    forget(me.username) // nothing of this person stays on the device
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
              <h2>{me.username}</h2>
              <span className="muted small">
                {me.is_admin ? 'Admin' : 'Member'} · {me.totp_enabled ? 'password + authenticator app' : 'password only'}
              </span>
            </div>
          </div>
          <button className="btn" onClick={() => signOut(false)}><Icon name="logout" size={16} /> Sign out</button>
          <button className="btn danger-btn" onClick={() => signOut(true)}>Sign out on all devices</button>
          <p className="muted small" style={{ margin: 0 }}>
            You stay signed in on this device until you sign out, or after 90 days without opening the app.
          </p>
        </section>
        <section className="card span-7">
          <div className="card-head"><h2>Two-factor sign-in</h2></div>
          <TwoFactor me={me} onDone={(text) => { toast(text); refreshMe(); activity.reload() }} />
        </section>
        <section className="card" style={{ gridColumn: '1 / -1' }}>
          <div className="card-head"><h2>Currency</h2></div>
          <CurrencySettings onDone={(text) => { toast(text); refreshMe() }} />
        </section>
        <section className="card span-5">
          <div className="card-head"><h2>Change password</h2></div>
          <ChangePassword needsCode={me.totp_enabled} onDone={() => { toast('Password changed'); activity.reload() }} />
        </section>
        <section className="card span-7">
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
                      <div className={`tx-title ${bad ? 'negative' : ''}`}>{eventLabel(e.event)}</div>
                      <div className="muted small">{[device(e.user_agent), e.ip].filter(Boolean).join(' · ')}</div>
                    </div>
                    <span className="muted small">{new Date(e.at * 1000).toLocaleString()}</span>
                  </div>
                )
              })}
            </div>
          )}
        </section>
        {me.is_admin && (
          <section className="card" style={{ gridColumn: '1 / -1' }}>
            <div className="card-head"><h2>Claude connector</h2></div>
            <Connector onChange={activity.reload} />
          </section>
        )}
        {me.is_admin && (
          <section className="card" style={{ gridColumn: '1 / -1' }}>
            <div className="card-head"><h2>People</h2></div>
            <People onChange={activity.reload} />
          </section>
        )}
      </div>
    </div>
  )
}

// main currency for totals, the live USD->IQD rate, and an optional own rate (e.g. the market rate)
function CurrencySettings({ onDone }: { onDone: (text: string) => void }) {
  const settings = useLoad(api.getCurrency)
  const [own, setOwn] = useState<string>()
  const [error, setError] = useState<string>()

  async function save(main: Currency, rate: number | null, text: string) {
    setError(undefined)
    try {
      await api.setCurrency(main, rate)
      setOwn(undefined)
      settings.reload()
      onDone(text)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  if (settings.error) return <p role="alert" className="error">{settings.error}</p>
  if (!settings.data) return <Loading />
  const s = settings.data
  const ownValue = own ?? (s.rate_override?.toString() ?? '')

  return (
    <div className="grid dash" style={{ alignItems: 'start' }}>
      <div className="stack span-5">
        <div className="spread">
          <span>Show totals, charts and budgets in</span>
          <Segmented label="Main currency" value={s.main_currency} options={CURRENCIES}
                     onChange={(c) => save(c, s.rate_override, `Totals now in ${c}`)} />
        </div>
        <p className="muted small" style={{ margin: 0 }}>
          Each entry keeps its own currency and the rate of the day it was saved, so past months don't change when the rate moves.
        </p>
      </div>
      <div className="stack span-7">
        <div>
          <div className="stat-label">Rate in use</div>
          <div className="stat-value" style={{ marginTop: 2 }}>1 USD = {rateLabel(s.iqd_per_usd)} IQD</div>
          <span className="muted small">
            {s.rate_override
              ? `Your own rate. Live official rate: ${rateLabel(s.live.rate)} IQD`
              : `Live: ${s.live.source}${s.live.as_of ? `, ${s.live.as_of}` : ''} (checked hourly)`}
          </span>
        </div>
        <form className="row" onSubmit={(e: FormEvent) => {
          e.preventDefault()
          save(s.main_currency, ownValue ? Number(ownValue) : null, ownValue ? 'Using your own rate' : 'Using the live rate')
        }}>
          <input className="input" type="number" step="0.01" min="501" max="4999" placeholder="Own rate, e.g. 1500"
                 aria-label="Own rate in IQD per USD" value={ownValue} onChange={(e) => setOwn(e.target.value)} />
          <button className="btn">Use my rate</button>
          {s.rate_override && (
            <button type="button" className="btn" onClick={() => save(s.main_currency, null, 'Using the live rate')}>Use live rate</button>
          )}
        </form>
        {error && <p role="alert" className="error small">{error}</p>}
      </div>
    </div>
  )
}

function TwoFactor({ me, onDone }: { me: Me; onDone: (text: string) => void }) {
  const [setup, setSetup] = useState<{ secret: string; qr: string }>()
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string>()

  async function attempt(action: () => Promise<void>, done: string) {
    setError(undefined)
    try {
      await action()
      setSetup(undefined); setCode(''); setPassword('')
      onDone(done)
    } catch (err) {
      setError((err as Error).message)
      setCode('')
    }
  }

  if (me.totp_enabled) {
    if (me.is_admin) {
      return <p className="muted" style={{ margin: 0 }}>On. The admin account always needs a code from the authenticator app.</p>
    }
    return (
      <form className="form" onSubmit={(e: FormEvent) => { e.preventDefault(); attempt(() => authApi.disable2fa(password, code), 'Two-factor sign-in turned off') }}>
        <p className="muted small" style={{ margin: 0 }}>On: signing in needs your password and a code from your app.</p>
        <label className="field">
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
        </label>
        <CodeField value={code} onChange={setCode} />
        {error && <p role="alert" className="error small">{error}</p>}
        <button className="btn danger-btn">Turn off two-factor sign-in</button>
      </form>
    )
  }

  if (!setup) {
    return (
      <div className="stack">
        <p className="muted small" style={{ margin: 0 }}>
          Off: signing in needs only your password. Turn it on so a stolen password isn't enough.
        </p>
        {error && <p role="alert" className="error small">{error}</p>}
        <button className="btn btn-primary" onClick={async () => {
          setError(undefined)
          try { setSetup(await authApi.setup2fa()) } catch (err) { setError((err as Error).message) }
        }}>
          <Icon name="lock" size={16} /> Turn on two-factor sign-in
        </button>
      </div>
    )
  }

  return (
    <form className="form" onSubmit={(e: FormEvent) => { e.preventDefault(); attempt(() => authApi.enable2fa(code), 'Two-factor sign-in turned on') }}>
      <p className="muted small" style={{ margin: 0 }}>
        1. Scan this with Google Authenticator, Authy, 1Password or similar. 2. Type the 6-digit code it shows.
      </p>
      <img className="qr" src={setup.qr} alt="QR code for your authenticator app" width={200} height={200} />
      <p className="muted small" style={{ margin: 0, wordBreak: 'break-all' }}>Can't scan? Enter this key: <code>{setup.secret}</code></p>
      <CodeField value={code} onChange={setCode} label="Code from the app" />
      {error && <p role="alert" className="error small">{error}</p>}
      <div className="row">
        <button className="btn btn-primary">Confirm and turn on</button>
        <button type="button" className="btn" onClick={() => { setSetup(undefined); setError(undefined) }}>Cancel</button>
      </div>
    </form>
  )
}

function ChangePassword({ needsCode, onDone }: { needsCode: boolean; onDone: () => void }) {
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
      <label className="field">
        New password (12+ characters)
        <input type="password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={12} maxLength={256}
               autoComplete="new-password" />
      </label>
      <label className="field">
        New password again
        <input type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} required autoComplete="new-password" />
      </label>
      {needsCode && <CodeField value={code} onChange={setCode} />}
      {error && <p role="alert" className="error small">{error}</p>}
      <button className="btn btn-primary">Change password</button>
      <span className="muted small">Every other device will be signed out.</span>
    </form>
  )
}

// admin: create accounts (each person gets their own private data), reset a forgotten password or a lost phone, delete
function People({ onChange }: { onChange: () => void }) {
  const users = useLoad(usersApi.list)
  const toast = useToast()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string>()

  async function run(action: () => Promise<unknown>, done: string) {
    setError(undefined)
    try {
      await action()
      toast(done)
      users.reload()
      onChange()
      return true
    } catch (err) {
      setError((err as Error).message)
      return false
    }
  }

  async function add(e: FormEvent) {
    e.preventDefault()
    if (await run(() => usersApi.create(username, password), `Account "${username}" created`)) {
      setUsername(''); setPassword('')
    }
  }

  function resetPassword(u: User) {
    const pw = prompt(`New password for ${u.username} (12+ characters). They'll be signed out everywhere.`)
    if (pw) run(() => usersApi.resetPassword(u.id, pw), `New password set for ${u.username}`)
  }

  return (
    <div className="stack">
      <p className="muted small" style={{ margin: 0 }}>
        Each person has their own private expenses, income, categories and budgets. Give them their username and password
        yourself; they can turn on two-factor sign-in in their Settings.
      </p>
      <form className="filters" onSubmit={add}>
        <input className="input" style={{ flex: 1, minWidth: 160 }} aria-label="New username" placeholder="Username"
               value={username} onChange={(e) => setUsername(e.target.value)} required pattern="[A-Za-z0-9._\-]{3,32}"
               title="3-32 letters, digits, dots, dashes or underscores" autoCapitalize="none" spellCheck={false} />
        <input className="input" style={{ flex: 1, minWidth: 160 }} aria-label="Their password" placeholder="Password (12+ characters)"
               type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={12}
               autoComplete="new-password" />
        <button className="btn btn-primary"><Icon name="plus" /> Add person</button>
      </form>
      {(error ?? users.error) && <p role="alert" className="error small">{error ?? users.error}</p>}
      {!users.data ? (
        <Loading />
      ) : (
        <div className="tx-list">
          {users.data.map((u) => (
            <div className="tx person" key={u.id}>
              <span className="tx-icon" style={{ background: '#7dd3fc22', color: '#7dd3fc' }}>{u.username[0].toUpperCase()}</span>
              <div style={{ minWidth: 0 }}>
                <div className="tx-title">{u.username}</div>
                <div className="muted small">
                  {u.is_admin ? 'Admin' : 'Member'} · {u.totp_enabled ? 'two-factor on' : 'password only'} · since{' '}
                  {new Date(u.created_at * 1000).toLocaleDateString()}
                </div>
              </div>
              {!u.is_admin && (
                <div className="tx-actions">
                  <button className="btn" onClick={() => resetPassword(u)}>Reset password</button>
                  {u.totp_enabled && (
                    <button className="btn" onClick={() => confirm(`Turn off two-factor for ${u.username}? Use this if they lost their phone.`)
                      && run(() => usersApi.reset2fa(u.id), `Two-factor turned off for ${u.username}`)}>
                      Turn off 2FA
                    </button>
                  )}
                  <button className="icon-btn danger" aria-label={`Delete ${u.username}`}
                          onClick={() => confirm(`Delete ${u.username} and ALL their data? This can't be undone.`)
                            && run(() => usersApi.remove(u.id), `Deleted ${u.username}`)}>
                    <Icon name="trash" size={16} />
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// Lets the Claude app read (never change) the admin's own finances, to talk about them with Claude.
function Connector({ onChange }: { onChange: () => void }) {
  const status = useLoad(connectorApi.status)
  const toast = useToast()
  const [key, setKey] = useState<string>()
  const [error, setError] = useState<string>()
  const url = `${location.origin}${import.meta.env.BASE_URL.replace(/\/$/, '')}${status.data?.path ?? '/mcp'}`

  async function run(action: () => Promise<void>, done: string) {
    setError(undefined)
    try {
      await action()
      toast(done)
      status.reload()
      onChange()
    } catch (err) {
      setError((err as Error).message)
    }
  }
  const newKey = () => {
    if (status.data?.key && !confirm('Make a new key? The old one stops working at once.')) return
    run(async () => setKey((await connectorApi.newKey()).key), 'New connector key made')
  }
  const revoke = () => {
    if (confirm('Revoke the key? Claude can no longer read your finances until you make a new one.')) {
      run(async () => { setKey(undefined); await connectorApi.revoke() }, 'Connector key revoked')
    }
  }

  if (!status.data) return <Loading />
  const k = status.data.key
  return (
    <div className="stack">
      <p className="muted small" style={{ margin: 0 }}>
        In the Claude app: Settings → Connectors → Add custom connector. Server URL <code>{url}</code>, and under
        request headers <code>Authorization: Bearer &lt;key&gt;</code>. Claude can only read your own data, never change it.
      </p>
      {key && (
        <p className="card" style={{ margin: 0, wordBreak: 'break-all' }}>
          Your key (shown only now, copy it): <code>{key}</code>
        </p>
      )}
      <p className="small" style={{ margin: 0 }}>
        {k ? `Key made ${new Date(k.created_at * 1000).toLocaleString()} · ${k.last_used ? `last used ${new Date(k.last_used * 1000).toLocaleString()}` : 'not used yet'}` : 'No key yet.'}
      </p>
      {error && <p role="alert" className="error small">{error}</p>}
      <div className="row">
        <button className="btn btn-primary" onClick={newKey}>{k ? 'Make a new key' : 'Make a key'}</button>
        {k && <button className="btn danger-btn" onClick={revoke}>Revoke</button>}
      </div>
    </div>
  )
}
