import { useState, type PointerEvent } from 'react'

export interface Point {
  time: number // milliseconds, like Date.now()
  value: number | null // null means we didn't get a reading
}

interface Props {
  title: string
  points: Point[]
  max: number
  format: (value: number) => string
  // the left edge of the graph, the right edge is now
  from: number
  to: number
}

const WIDTH = 300
const HEIGHT = 80
// readings come every 30 seconds, so a bigger hole means the world was off
const GAP = 90_000

const clock = (time: number) => new Date(time).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })

/** One small line graph. Nothing fancy, just an svg with a polyline. */
export default function Graph({ title, points, max, format, from, to }: Props) {
  const [hovered, setHovered] = useState<Point | null>(null)

  const x = (time: number) => ((time - from) / (to - from)) * WIDTH
  const y = (value: number) => HEIGHT - (Math.min(value, max) / max) * HEIGHT

  // split the line wherever a reading is missing, so a hole doesn't look like a straight ramp
  const lines: Point[][] = []
  let last: Point | null = null
  for (const point of points) {
    if (point.value === null) {
      last = null
      continue
    }
    if (!last || point.time - last.time > GAP) lines.push([])
    lines[lines.length - 1].push(point)
    last = point
  }

  const latest = [...points].reverse().find((p) => p.value !== null)
  const shown = hovered ?? latest

  function hover(e: PointerEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect()
    const time = from + ((e.clientX - box.left) / box.width) * (to - from)
    // the closest reading to where the mouse is
    let best: Point | null = null
    for (const point of points) {
      if (!best || Math.abs(point.time - time) < Math.abs(best.time - time)) best = point
    }
    setHovered(best)
  }

  return (
    <figure className="graph">
      <figcaption>
        <span>{title}</span>
        <strong>
          {shown ? (shown.value === null ? 'no answer' : format(shown.value)) : '-'}
          {hovered && <small> at {clock(hovered.time)}</small>}
        </strong>
      </figcaption>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="none"
        onPointerMove={hover}
        onPointerLeave={() => setHovered(null)}
        role="img"
        aria-label={`${title}, last hour. Now: ${latest?.value != null ? format(latest.value) : 'unknown'}`}
      >
        <line className="grid" x1={0} x2={WIDTH} y1={HEIGHT / 2} y2={HEIGHT / 2} />
        <line className="grid" x1={0} x2={WIDTH} y1={HEIGHT} y2={HEIGHT} />
        {lines.map((line, i) =>
          line.length === 1 ? (
            // a line with no length and round ends is a dot that doesn't get stretched like a circle would
            <line key={i} className="dot" x1={x(line[0].time)} x2={x(line[0].time)} y1={y(line[0].value!)} y2={y(line[0].value!)} />
          ) : (
            <polyline key={i} points={line.map((p) => `${x(p.time)},${y(p.value!)}`).join(' ')} />
          ),
        )}
        {hovered && <line className="cursor" x1={x(hovered.time)} x2={x(hovered.time)} y1={0} y2={HEIGHT} />}
      </svg>
      <div className="graph-scale">
        <span>1 hour ago</span>
        <span>top: {format(max)}</span>
        <span>now</span>
      </div>
    </figure>
  )
}
