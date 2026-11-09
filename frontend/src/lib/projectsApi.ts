// ---------------------------------------------------------------------------
// Typed client for the backend projects API (proxied through `/api` in dev).
// Mirrors backend/src/syfu/schemas/project.py.
// ---------------------------------------------------------------------------

export type SdlcModel = 'classic-waterfall' | 'interactive-waterfall' | 'spiral'

export interface Project {
  id: string
  title: string
  description: string | null
  sdlcModel: SdlcModel
  aiTickets: boolean
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const body = await res.json()
      if (body && body.detail) {
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
      }
    } catch {
      /* non-json error body */
    }
    throw new Error(detail)
  }
  return (await res.json()) as T
}

/** GET /api/projects — list every project. */
export async function listProjects(): Promise<Project[]> {
  return handle<Project[]>(await fetch('/api/projects'))
}
