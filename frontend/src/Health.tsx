import { useCallback, useEffect, useState } from 'react'
import { getHealth, type Health as HealthData } from './api'
import Graph from './Graph'

const HOUR = 60 * 60 * 1000

export default function Health({ worldId, online }: { worldId: number; online: boolean }) {
  const [health, setHealth] = useState<HealthData | null>(null)
  const [now, setNow] = useState(Date.now())

  const refresh = useCallback(async () => {
    try {
      setHealth(await getHealth(worldId))
      setNow(Date.now())
    } catch {
      // the page already says it when the backend is gone
    }
  }, [worldId])

  useEffect(() => {
    refresh()
    const timer = setInterval(refresh, 10000)
    return () => clearInterval(timer)
  }, [refresh])

  if (!health) return null

  const samples = health.samples.map((s) => ({ ...s, time: new Date(s.taken_at).getTime() }))
  const points = (pick: (s: (typeof samples)[number]) => number | null) =>
    samples.map((s) => ({ time: s.time, value: pick(s) }))
  const mostPlayers = Math.max(1, ...samples.map((s) => s.players ?? 0))
  const busiest = Math.max(100, ...samples.map((s) => s.cpu_percent))

  let autoStop = `It stops by itself after ${health.auto_stop_minutes} minutes with nobody on.`
  if (health.auto_stop_minutes === 0) autoStop = "It doesn't stop by itself."
  else if (online && health.stops_in_seconds !== null) {
    const minutes = Math.ceil(health.stops_in_seconds / 60)
    autoStop = `Nobody's on, so it stops by itself in ${minutes} minute${minutes === 1 ? '' : 's'}.`
  }

  return (
    <section className="panel health">
      <h2>Health</h2>
      <p className="hint">{autoStop} It gets backed up when it does.</p>
      {samples.length === 0 ? (
        <p className="hint readings">No readings from the last hour. They show up while the world is running.</p>
      ) : (
        <div className="graphs">
          <Graph
            title="CPU"
            points={points((s) => s.cpu_percent)}
            max={busiest}
            format={(v) => `${Math.round(v)}%`}
            from={now - HOUR}
            to={now}
          />
          <Graph
            title="Memory"
            points={points((s) => s.memory_mb)}
            max={health.memory_limit_mb}
            format={(v) => `${(v / 1024).toFixed(1)} GB`}
            from={now - HOUR}
            to={now}
          />
          <Graph
            title="Players"
            points={points((s) => s.players)}
            max={mostPlayers}
            format={(v) => `${v}`}
            from={now - HOUR}
            to={now}
          />
        </div>
      )}
    </section>
  )
}
