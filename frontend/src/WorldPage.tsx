import { useCallback, useEffect, useState } from 'react'
import { getWorld, startWorld, stopWorld, type World } from './api'
import AddressButton from './AddressButton'
import Backups from './Backups'
import Console from './Console'
import Health from './Health'
import Landscape from './Landscape'
import Share from './Share'
import { useFollow } from './useFollow'
import { useLive } from './useLive'

export default function WorldPage({ id }: { id: number }) {
  const [world, setWorld] = useState<World | null>(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  // on its own, because the refresh every 3 seconds clears the other one
  const [actionError, setActionError] = useState('')

  const refresh = useCallback(async () => {
    try {
      setWorld(await getWorld(id))
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
  }, [id])

  useEffect(() => {
    refresh()
    const timer = setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [refresh])

  const status = world?.status ?? 'offline'
  const online = status === 'online'
  const running = status !== 'offline' && status !== 'crashed'
  const { lines, players } = useLive(id, running)
  const followChat = useFollow<HTMLUListElement>()
  const chat = lines.filter((line) => line.type !== 'log')

  async function run(label: string, action: () => Promise<unknown>) {
    setBusy(label)
    try {
      await action()
    } finally {
      await refresh()
      setBusy('')
    }
  }

  async function startOrStop(label: string, action: () => Promise<World>) {
    setActionError('')
    try {
      await run(label, action)
    } catch (e) {
      setActionError((e as Error).message)
    }
  }

  return (
    <main>
      <a className="back" href="#/">All worlds</a>
      {error && <p className="error banner" role="alert">{error}</p>}
      {actionError && <p className="error banner" role="alert">{actionError}</p>}

      {world && (
        <>
          <div className="scene">
            <Landscape seed={world.id} awake={online} />
            <span className={`status ${(busy || status).replace(' ', '-')}`} role="status">
              {busy || status}
            </span>
          </div>

          <header className="world-head">
            <div>
              <h1>{world.name}</h1>
              <p>{world.mode}, {world.difficulty}, {world.version}</p>
            </div>
            <div className="actions">
              {online && <AddressButton address={world.address} />}
              {running ? (
                <button disabled={!!busy} onClick={() => startOrStop('stopping', () => stopWorld(id))}>Stop</button>
              ) : (
                <button
                  className="primary"
                  disabled={!!busy}
                  onClick={() => startOrStop('starting', () => startWorld(id))}
                >
                  Start
                </button>
              )}
            </div>
          </header>

          <div className="world-grid">
            <section className="panel">
              <h2>Online now</h2>
              {!online && <p className="hint">The world isn't up.</p>}
              {online && players === null && <p className="hint">Can't tell who's on right now.</p>}
              {online && players?.length === 0 && <p className="hint">Nobody's on.</p>}
              {online && players && (
                <ul className="players">
                  {players.map((name) => <li key={name}>{name}</li>)}
                </ul>
              )}
            </section>

            <section className="panel">
              <h2>Chat</h2>
              {chat.length === 0 && <p className="hint">No chat yet.</p>}
              <ul className="chat" {...followChat} tabIndex={0} aria-label="Chat messages">
                {chat.slice(-50).map((line, i) => (
                  <li key={i} className={line.type}>
                    {line.type === 'chat' && <strong>{line.player ?? 'Server'}: </strong>}
                    {line.text}
                  </li>
                ))}
              </ul>
            </section>

            <Share worldId={id} online={online} busy={!!busy} />
            <Health worldId={id} online={online} />
            <Console worldId={id} lines={lines} online={online} />
            <Backups worldId={id} status={status} busy={!!busy} run={run} />
          </div>
        </>
      )}
    </main>
  )
}
