// a little blocky landscape for each world. same world = same hills every time
const COLS = 32
const ROWS = 12

function randomFrom(seed: number) {
  let n = (seed * 9301 + 49297) % 233280
  return () => {
    n = (n * 9301 + 49297) % 233280
    return n / 233280
  }
}

function makeHills(seed: number) {
  const random = randomFrom(seed)
  const heights: number[] = []
  let h = 3 + Math.floor(random() * 3)
  for (let x = 0; x < COLS; x++) {
    if (random() < 0.45) h += random() < 0.5 ? -1 : 1
    h = Math.max(2, Math.min(6, h))
    heights.push(h)
  }
  const trees = heights.map((_, x) => x > 1 && x < COLS - 2 && x % 5 === seed % 5 && random() < 0.7)
  const stars = Array.from({ length: 14 }, () => [random() * COLS, random() * 5])
  return { heights, trees, stars }
}

export default function Landscape({ seed, awake }: { seed: number; awake: boolean }) {
  const { heights, trees, stars } = makeHills(seed)
  return (
    <svg
      className={`landscape ${awake ? 'day' : 'night'}`}
      viewBox={`0 0 ${COLS} ${ROWS}`}
      preserveAspectRatio="xMidYMax slice"
      shapeRendering="crispEdges"
      aria-hidden="true"
    >
      <rect className="sky" width={COLS} height={ROWS} />
      {stars.map(([x, y], i) => (
        <rect key={i} className="star" x={x} y={y} width="0.25" height="0.25" />
      ))}
      <rect className="sun" x="25" y="1.5" width="2" height="2" />
      {heights.map((h, x) => {
        const top = ROWS - h
        return (
          <g key={x}>
            <rect className="dirt" x={x} y={top} width="1.02" height={h} />
            <rect className="grass" x={x} y={top} width="1.02" height="1" />
            {trees[x] && (
              <>
                <rect className="trunk" x={x} y={top - 2} width="1" height="2" />
                <rect className="leaves" x={x - 1} y={top - 4} width="3" height="2" />
              </>
            )}
          </g>
        )
      })}
    </svg>
  )
}
