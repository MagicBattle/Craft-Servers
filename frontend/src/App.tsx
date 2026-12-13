import { useEffect, useState } from 'react'
import WorldList from './WorldList'
import WorldPage from './WorldPage'

// two pages don't need a router library. the world id goes after the #
// so refresh and the back button still work
function worldFromUrl() {
  const match = location.hash.match(/^#\/worlds\/(\d+)$/)
  return match ? Number(match[1]) : null
}

export default function App() {
  const [worldId, setWorldId] = useState(worldFromUrl)

  useEffect(() => {
    const onChange = () => setWorldId(worldFromUrl())
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])

  return worldId === null ? <WorldList /> : <WorldPage key={worldId} id={worldId} />
}
