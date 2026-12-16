import { useEffect, useState } from 'react'
import { getAccount, logOut, type Account } from './api'
import Login from './Login'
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
  const [account, setAccount] = useState<Account | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const onChange = () => setWorldId(worldFromUrl())
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])

  // ask once who we are. if the backend isn't up yet, keep trying
  useEffect(() => {
    let retry: number | undefined
    async function check() {
      try {
        setAccount(await getAccount())
        setError('')
      } catch (e) {
        setError((e as Error).message)
        retry = setTimeout(check, 3000)
      }
    }
    check()
    return () => clearTimeout(retry)
  }, [])

  // any request that comes back "log in first" sends us back to the login page
  useEffect(() => {
    const onLoggedOut = () => setAccount((a) => a && { ...a, username: null })
    window.addEventListener('logged-out', onLoggedOut)
    return () => window.removeEventListener('logged-out', onLoggedOut)
  }, [])

  async function leave() {
    await logOut().catch(() => {})
    setAccount((a) => a && { ...a, username: null })
  }

  if (!account) {
    return (
      <main>
        {error && <p className="error banner" role="alert">{error}</p>}
      </main>
    )
  }
  if (!account.username) {
    return <Login setup={account.setup_needed} onDone={setAccount} />
  }
  return worldId === null ? (
    <WorldList username={account.username} onLogOut={leave} />
  ) : (
    <WorldPage key={worldId} id={worldId} />
  )
}
