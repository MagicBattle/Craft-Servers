import { useState } from 'react'
import { deleteWorld, startWorld, stopWorld, type World } from './api'
import Landscape from './Landscape'

interface Props {
  world: World
  onChange: () => Promise<void>
}

export default function WorldCard({ world, onChange }: Props) {
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const [confirming, setConfirming] = useState(false)

  const canStart = world.status === 'offline' || world.status === 'crashed'
  const label = busy || world.status

  async function run(text: string, action: () => Promise<unknown>) {
    setBusy(text)
    setError('')
    try {
      await action()
      await onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy('')
    }
  }

  async function copyAddress() {
    try {
      await navigator.clipboard.writeText(world.address)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      setError("Couldn't copy it, you'll have to type the address in")
    }
  }

  return (
    <article className="card">
      <div className="scene">
        <Landscape seed={world.id} awake={world.status === 'online'} />
        <span className={`status ${label.replace(' ', '-')}`} role="status">
          {label}
        </span>
      </div>

      <div className="card-body">
        <h2>{world.name}</h2>
        <p className="details">
          {world.mode}, {world.difficulty}, {world.version}
        </p>

        {world.status === 'online' ? (
          <button className="address" onClick={copyAddress} title="Copy address">
            <code>{world.address}</code>
            <span>{copied ? 'Copied' : 'Copy'}</span>
          </button>
        ) : (
          <p className="hint">
            {world.status === 'starting' && 'Loading the world, this takes about a minute.'}
            {world.status === 'offline' && 'Start it to get an address you can join.'}
            {world.status === 'crashed' && 'It stopped by itself. Your world is still saved.'}
            {world.status === 'not responding' && "It's running but not answering. Try stopping it."}
          </p>
        )}

        {error && <p className="error" role="alert">{error}</p>}

        {confirming ? (
          <div className="confirm">
            <p>Delete {world.name} and everything built in it? You can't undo this.</p>
            <div className="actions">
              <button
                className="danger"
                disabled={!!busy}
                onClick={() => run('deleting', () => deleteWorld(world.id))}
              >
                Delete world
              </button>
              <button disabled={!!busy} onClick={() => setConfirming(false)}>Keep it</button>
            </div>
          </div>
        ) : (
          <div className="actions">
            {canStart ? (
              <button
                className="primary"
                disabled={!!busy}
                onClick={() => run('starting', () => startWorld(world.id))}
              >
                Start
              </button>
            ) : (
              <button disabled={!!busy} onClick={() => run('stopping', () => stopWorld(world.id))}>
                Stop
              </button>
            )}
            <button className="quiet" disabled={!!busy} onClick={() => setConfirming(true)}>
              Delete
            </button>
          </div>
        )}
      </div>
    </article>
  )
}
