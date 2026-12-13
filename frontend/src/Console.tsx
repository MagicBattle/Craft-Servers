import { useEffect, useRef, useState, type FormEvent } from 'react'
import { sendCommand } from './api'
import type { LogLine } from './useLive'

interface Props {
  worldId: number
  lines: LogLine[]
  online: boolean
}

export default function Console({ worldId, lines, online }: Props) {
  const [command, setCommand] = useState('')
  const [answer, setAnswer] = useState('')
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const log = useRef<HTMLDivElement>(null)
  const atBottom = useRef(true)

  // follow new lines, unless they scrolled up to read something
  useEffect(() => {
    if (log.current && atBottom.current) log.current.scrollTop = log.current.scrollHeight
  }, [lines])

  function onScroll() {
    const el = log.current!
    atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSending(true)
    setError('')
    setAnswer('')
    try {
      const { output } = await sendCommand(worldId, command)
      setAnswer(output || 'Sent.')
      setCommand('')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSending(false)
    }
  }

  return (
    <section className="panel console">
      <h2>Console</h2>
      {/* react escapes all of this, so names and chat can't put html on the page */}
      <div className="log" ref={log} onScroll={onScroll} tabIndex={0} aria-label="Server log">
        {lines.length === 0 && <p>Nothing here until the world has been started.</p>}
        {lines.map((line, i) => (
          <p key={i} className={line.level.toLowerCase()}>
            <time>{new Date(line.time).toLocaleTimeString()}</time>{' '}
            {line.type === 'chat' ? `<${line.player ?? 'Server'}> ${line.text}` : line.text}
          </p>
        ))}
      </div>
      <form onSubmit={submit}>
        <input
          value={command}
          onChange={(e) => setCommand(e.target.value)}
          placeholder={online ? 'time set day' : 'Start the world to send commands'}
          aria-label="Command"
          maxLength={256}
          disabled={!online}
          autoComplete="off"
          spellCheck={false}
          required
        />
        <button className="primary" disabled={!online || sending}>Send</button>
      </form>
      {answer && <p className="answer" role="status">{answer}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  )
}
