import { useEffect, useState } from 'react'

export interface LogLine {
  type: 'log' | 'chat' | 'join' | 'leave' | 'death'
  time: string
  level: string
  player: string | null
  text: string
}

const MAX_LINES = 500

/** The world's log and who's on, kept up to date over a websocket. */
export function useLive(worldId: number, running: boolean) {
  const [lines, setLines] = useState<LogLine[]>([])
  // null means we don't know, which is different from nobody being on
  const [players, setPlayers] = useState<string[] | null>(null)

  useEffect(() => {
    let socket: WebSocket
    let retry: number | undefined
    let left = false

    function connect() {
      const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
      socket = new WebSocket(`${scheme}://${location.host}/api/worlds/${worldId}/live`)
      // every new connection sends the recent log again, so start over
      let first = true

      socket.onmessage = (e) => {
        if (left) return
        const data = JSON.parse(e.data)
        if (data.lines) {
          const startOver = first
          first = false
          setLines((prev) => (startOver ? data.lines : [...prev, ...data.lines]).slice(-MAX_LINES))
        } else {
          setPlayers(data.players)
        }
      }

      socket.onclose = () => {
        if (left) return
        setPlayers(null)
        // a stopped server closes it on purpose, anything else is worth another try
        if (running) retry = setTimeout(connect, 3000)
      }
    }

    connect()
    return () => {
      left = true
      clearTimeout(retry)
      socket.close()
    }
  }, [worldId, running])

  return { lines, players }
}
