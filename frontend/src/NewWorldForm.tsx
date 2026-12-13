import { useState, type FormEvent } from 'react'
import { createWorld } from './api'

interface Props {
  onCreated: () => Promise<void>
  onCancel: () => void
}

export default function NewWorldForm({ onCreated, onCancel }: Props) {
  const [name, setName] = useState('')
  const [version, setVersion] = useState('26.3')
  const [mode, setMode] = useState('survival')
  const [difficulty, setDifficulty] = useState('normal')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      await createWorld({ name, version, mode, difficulty })
      await onCreated()
    } catch (err) {
      setError((err as Error).message)
      setSaving(false)
    }
  }

  return (
    <form className="new-world" onSubmit={submit}>
      <label className="wide">
        Name
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={32}
          pattern="[A-Za-z0-9 _'\-]+"
          title="Letters, numbers, spaces, dashes and apostrophes"
          required
          autoFocus
        />
      </label>
      <label>
        Mode
        <select value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="survival">Survival</option>
          <option value="creative">Creative</option>
          <option value="adventure">Adventure</option>
        </select>
      </label>
      <label>
        Difficulty
        <select value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
          <option value="peaceful">Peaceful</option>
          <option value="easy">Easy</option>
          <option value="normal">Normal</option>
          <option value="hard">Hard</option>
        </select>
      </label>
      <label>
        Version
        <input
          value={version}
          onChange={(e) => setVersion(e.target.value)}
          pattern="\d+\.\d+(\.\d+)?"
          title="A release like 26.3 or 1.21.8"
          required
        />
      </label>
      {error && <p className="error wide" role="alert">{error}</p>}
      <div className="actions wide">
        <button className="primary" disabled={saving}>Create world</button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  )
}
