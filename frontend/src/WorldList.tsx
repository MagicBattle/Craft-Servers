import { useCallback, useEffect, useState } from 'react'
import { listWorlds, type World } from './api'
import NewWorldForm from './NewWorldForm'
import WorldCard from './WorldCard'

interface Props {
  username: string
  onLogOut: () => void
}

export default function WorldList({ username, onLogOut }: Props) {
  const [worlds, setWorlds] = useState<World[] | null>(null)
  const [error, setError] = useState('')
  const [creating, setCreating] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setWorlds(await listWorlds())
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  // check every 3 seconds so the status updates by itself
  useEffect(() => {
    refresh()
    const timer = setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [refresh])

  const online = worlds?.filter((w) => w.status === 'online').length ?? 0

  return (
    <main>
      <header>
        <div>
          <h1>Craft Servers</h1>
          {worlds && worlds.length > 0 && (
            <p>{online} of {worlds.length} online</p>
          )}
        </div>
        <div className="actions">
          <button className="quiet" onClick={onLogOut} title={`Logged in as ${username}`}>Log out</button>
          {!creating && (
            <button className="primary" onClick={() => setCreating(true)}>New world</button>
          )}
        </div>
      </header>

      {error && <p className="error banner" role="alert">{error}</p>}

      {creating && (
        <NewWorldForm
          onCancel={() => setCreating(false)}
          onCreated={async () => {
            await refresh()
            setCreating(false)
          }}
        />
      )}

      {worlds?.length === 0 && !creating && (
        <p className="empty">No worlds yet. Make one and you can be playing in a minute.</p>
      )}

      <section className="worlds">
        {worlds?.map((w) => <WorldCard key={w.id} world={w} onChange={refresh} />)}
      </section>
    </main>
  )
}
