import { useCallback, useEffect, useState } from 'react'
import { listBackups, makeBackup, restoreBackup, type Backup, type Status } from './api'

interface Props {
  worldId: number
  status: Status
  busy: boolean
  // the page runs it, so start and stop are off while it's going
  run: (label: string, action: () => Promise<unknown>) => Promise<void>
}

const reasons: Record<string, string> = {
  manual: 'made by you',
  stop: 'made when it stopped',
  'before-restore': 'made before a restore',
}

const when = (backup: Backup) =>
  new Date(backup.created_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'medium' })
const size = (bytes: number) => `${(bytes / 1024 / 1024).toFixed(1)} MB`

export default function Backups({ worldId, status, busy, run }: Props) {
  const [backups, setBackups] = useState<Backup[] | null>(null)
  const [picked, setPicked] = useState<Backup | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const stopped = status === 'offline' || status === 'crashed'

  const refresh = useCallback(async () => {
    try {
      setBackups(await listBackups(worldId))
    } catch {
      // the page already says it when the backend is gone
    }
  }, [worldId])

  useEffect(() => {
    refresh()
    const timer = setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [refresh])

  async function job(label: string, action: () => Promise<unknown>, done: string) {
    setMessage('')
    setError('')
    try {
      await run(label, action)
      setMessage(done)
      setPicked(null)
    } catch (e) {
      setError((e as Error).message)
    }
    await refresh()
  }

  return (
    <section className="panel backups">
      <div className="panel-head">
        <h2>Backups</h2>
        <button
          disabled={busy || !(stopped || status === 'online')}
          onClick={() => job('backing up', () => makeBackup(worldId), 'Backed up.')}
        >
          Back up now
        </button>
      </div>
      <p className="hint">
        It also makes one every time the world stops, and keeps the newest 10.
        {!stopped && ' Stop the world to restore one.'}
      </p>

      {message && <p className="answer" role="status">{message}</p>}
      {error && <p className="error" role="alert">{error}</p>}

      <ul>
        {backups?.map((backup) => (
          <li key={backup.name}>
            <div className="backup">
              <div>
                <strong>{when(backup)}</strong>
                <p className="hint">{reasons[backup.kind] ?? backup.kind}, {size(backup.size_bytes)}</p>
              </div>
              {picked?.name !== backup.name && (
                <button disabled={busy || !stopped} onClick={() => setPicked(backup)}>Restore</button>
              )}
            </div>
            {picked?.name === backup.name && (
              <div className="confirm">
                <p>
                  Put the world back to how it was on {when(backup)}? Everything built after that
                  goes away. The world gets backed up first, so you can still go back.
                </p>
                <div className="actions">
                  <button
                    className="danger"
                    disabled={busy || !stopped}
                    onClick={() =>
                      job(
                        'restoring',
                        () => restoreBackup(worldId, backup.name),
                        `Restored the backup from ${when(backup)}.`,
                      )
                    }
                  >
                    Restore this backup
                  </button>
                  <button disabled={busy} onClick={() => setPicked(null)}>Keep the world as it is</button>
                </div>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}
