import { useState, type FormEvent } from 'react'
import { logIn, setUp, type Account } from './api'

interface Props {
  // true on the very first visit, before there's any account
  setup: boolean
  onDone: (account: Account) => void
}

export default function Login({ setup, onDone }: Props) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      onDone(await (setup ? setUp : logIn)(username, password))
    } catch (err) {
      setError((err as Error).message)
      setSaving(false)
    }
  }

  return (
    <main className="login">
      <h1>Craft Servers</h1>
      <p className="hint">
        {setup
          ? 'Make the account for this site. Signup closes after this one.'
          : 'Log in to see your worlds.'}
      </p>
      <form className="new-world" onSubmit={submit}>
        <label className="wide">
          Username
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            maxLength={32}
            minLength={setup ? 3 : undefined}
            pattern={setup ? '[A-Za-z0-9_\\-]+' : undefined}
            title={setup ? 'Letters, numbers, dashes and underscores' : undefined}
            autoComplete="username"
            required
            autoFocus
          />
        </label>
        <label className="wide">
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            maxLength={128}
            minLength={setup ? 8 : undefined}
            autoComplete={setup ? 'new-password' : 'current-password'}
            required
          />
          {setup && <small>At least 8 characters.</small>}
        </label>
        {error && <p className="error wide" role="alert">{error}</p>}
        <div className="actions wide">
          <button className="primary" disabled={saving}>{setup ? 'Make account' : 'Log in'}</button>
        </div>
      </form>
    </main>
  )
}
