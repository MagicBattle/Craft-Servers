export type Status = 'offline' | 'starting' | 'online' | 'not responding' | 'crashed'

export interface World {
  id: number
  name: string
  version: string
  mode: string
  difficulty: string
  memory_mb: number
  address: string
  status: Status
}

export interface Backup {
  name: string
  kind: string
  created_at: string
  size_bytes: number
}

export interface Sample {
  taken_at: string
  cpu_percent: number
  memory_mb: number
  players: number | null // null means the server didn't answer
}

export interface Health {
  auto_stop_minutes: number
  stops_in_seconds: number | null
  memory_limit_mb: number
  samples: Sample[]
}

export interface Share {
  address: string | null // null when it isn't shared
  players: string[] | null // who can join, null when the world isn't up
}

export interface Account {
  setup_needed: boolean
  username: string | null // null when this browser isn't logged in
}

export interface NewWorld {
  name: string
  version: string
  mode: string
  difficulty: string
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let resp: Response
  try {
    resp = await fetch(`/api${path}`, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new Error("Can't reach the backend. Is it running?")
  }
  // the login ran out or someone logged out in another tab. App listens for this
  // and shows the login page. a wrong password on the login page is a 401 too, so not that one
  if (resp.status === 401 && path !== '/login') {
    window.dispatchEvent(new Event('logged-out'))
  }
  if (!resp.ok) {
    const data = await resp.json().catch(() => null)
    // validation errors come back as a list, everything else is just a string
    const detail = Array.isArray(data?.detail) ? data.detail[0].msg : data?.detail
    throw new Error(detail ?? "Can't reach the backend. Is it running?")
  }
  return resp.status === 204 ? (undefined as T) : resp.json()
}

export const listWorlds = () => call<World[]>('GET', '/worlds')
export const getWorld = (id: number) => call<World>('GET', `/worlds/${id}`)
export const createWorld = (world: NewWorld) => call<World>('POST', '/worlds', world)
export const startWorld = (id: number) => call<World>('POST', `/worlds/${id}/start`)
export const stopWorld = (id: number) => call<World>('POST', `/worlds/${id}/stop`)
export const sendCommand = (id: number, command: string) =>
  call<{ output: string }>('POST', `/worlds/${id}/command`, { command })
export const listBackups = (id: number) => call<Backup[]>('GET', `/worlds/${id}/backups`)
export const makeBackup = (id: number) => call<Backup[]>('POST', `/worlds/${id}/backups`)
export const restoreBackup = (id: number, name: string) =>
  call<Backup[]>('POST', `/worlds/${id}/backups/${name}/restore`)
export const getHealth = (id: number) => call<Health>('GET', `/worlds/${id}/health`)
export const getShare = (id: number) => call<Share>('GET', `/worlds/${id}/share`)
export const share = (id: number) => call<Share>('POST', `/worlds/${id}/share`)
export const stopSharing = (id: number) => call<Share>('DELETE', `/worlds/${id}/share`)
export const addPlayer = (id: number, name: string) =>
  call<Share>('POST', `/worlds/${id}/share/players`, { name })
export const removePlayer = (id: number, name: string) =>
  call<Share>('POST', `/worlds/${id}/share/players/remove`, { name })
export const deleteWorld = (id: number) => call<void>('DELETE', `/worlds/${id}`)
export const getAccount = () => call<Account>('GET', '/account')
export const setUp = (username: string, password: string) =>
  call<Account>('POST', '/setup', { username, password })
export const logIn = (username: string, password: string) =>
  call<Account>('POST', '/login', { username, password })
export const logOut = () => call<void>('POST', '/logout')
