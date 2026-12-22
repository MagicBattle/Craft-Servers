import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { addPlayer, getShare, removePlayer, share, stopSharing, type Share as ShareInfo } from './api'
import AddressButton from './AddressButton'

interface Props {
  worldId: number
  online: boolean
  // the page is starting, stopping or backing up
  busy: boolean
}

export default function Share({ worldId, online, busy }: Props) {
  const [info, setInfo] = useState<ShareInfo | null>(null)
  const [name, setName] = useState('')
  const [working, setWorking] = useState('')
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    try {
      setInfo(await getShare(worldId))
    } catch {
      // the page already says it when the backend is gone
    }
  }, [worldId])

  // the tunnel can drop by itself, so keep checking that the address still works
  useEffect(() => {
    setInfo(null)
    if (!online) return
    refresh()
    const timer = setInterval(refresh, 30_000)
    return () => clearInterval(timer)
  }, [online, refresh])

  async function run(label: string, action: () => Promise<ShareInfo>) {
    setWorking(label)
    setError('')
    try {
      setInfo(await action())
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setWorking('')
    }
  }

  async function add(e: FormEvent) {
    e.preventDefault()
    if (await run('adding', () => addPlayer(worldId, name))) setName('')
  }

  const players = info?.players ?? []
  const disabled = busy || !!working

  return (
    <section className="panel share">
      <div className="panel-head">
        <h2>Share with friends</h2>
        {online && info?.address && (
          <button disabled={disabled} onClick={() => run('stopping', () => stopSharing(worldId))}>
            Stop sharing
          </button>
        )}
        {online && info && !info.address && (
          <button
            className="primary"
            disabled={disabled || players.length === 0}
            onClick={() => run('sharing', () => share(worldId))}
          >
            {working === 'sharing' ? 'Sharing...' : 'Share'}
          </button>
        )}
      </div>

      {!online && <p className="hint">Start the world to share it.</p>}
      {online && info?.address && (
        <>
          <p className="hint">Send this to your friends. It stops working after an hour or when the world stops, and then you can share it again.</p>
          <AddressButton address={info.address} />
        </>
      )}
      {online && info && !info.address && (
        <p className="hint">
          Makes an address friends can join from anywhere for up to an hour. It goes through
          pinggy.io, and the address has your home IP in it, so only send it to people you trust.
          {players.length === 0 && ' Add at least one player first.'}
        </p>
      )}

      {online && info && (
        <>
          <h3>Who can join</h3>
          <p className="hint">Once you share it, only these players can join. Add yourself too.</p>
          <ul>
            {players.map((player) => (
              <li key={player}>
                <span>{player}</span>
                <button
                  className="quiet"
                  disabled={disabled}
                  aria-label={`Remove ${player}`}
                  onClick={() => run('removing', () => removePlayer(worldId, player))}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
          <form onSubmit={add}>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Minecraft username"
              aria-label="Minecraft username"
              maxLength={16}
              pattern="[A-Za-z0-9_]+"
              title="Letters, numbers and underscores"
              required
            />
            <button disabled={disabled}>Add</button>
          </form>
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  )
}
