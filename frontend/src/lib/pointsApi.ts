// ---------------------------------------------------------------------------
// Shared client for "points" — the sub-items attached to tasks, projects and
// agendas. Mirrors backend/src/syfu/schemas/point.py and the
// `/{id}/points` routes registered by backend/src/syfu/api/routers/_common.py.
// ---------------------------------------------------------------------------

export interface Point {
  id: string
  title: string
  description: string
}

export interface PointDraft {
  title: string
  description: string
}

export interface PointUpdate {
  id: string
  title?: string | null
  description?: string | null
}

export async function handle<T>(res: Response): Promise<T> {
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

export interface PointsClient {
  list(parentId: string): Promise<Point[]>
  add(parentId: string, points: PointDraft[]): Promise<Point[]>
  update(parentId: string, points: PointUpdate[]): Promise<{ message: string }>
  remove(parentId: string, ids: string[]): Promise<{ message: string }>
}

/** Build a points client for a parent resource, e.g. `/api/tasks`. */
export function pointsClient(base: string): PointsClient {
  const url = (parentId: string) => `${base}/${parentId}/points`
  const json = (method: string, body: unknown): RequestInit => ({
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  return {
    async list(parentId) {
      return handle<Point[]>(await fetch(url(parentId)))
    },
    async add(parentId, points) {
      return handle<Point[]>(await fetch(url(parentId), json('POST', points)))
    },
    async update(parentId, points) {
      return handle<{ message: string }>(await fetch(url(parentId), json('PATCH', points)))
    },
    async remove(parentId, ids) {
      return handle<{ message: string }>(await fetch(url(parentId), json('DELETE', { ids })))
    },
  }
}
