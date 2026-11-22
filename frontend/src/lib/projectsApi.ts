// ---------------------------------------------------------------------------
// Typed client for the backend projects API (proxied through `/api` in dev).
// Mirrors backend/src/syfu/schemas/project.py and api/routers/projects.py.
// ---------------------------------------------------------------------------

import { handle, pointsClient, type Point, type PointDraft } from './pointsApi'

export type { Point, PointDraft, PointUpdate } from './pointsApi'

export type SdlcModel = 'classic-waterfall' | 'interactive-waterfall' | 'spiral'

export interface Project {
  id: string
  title: string
  description: string | null
  sdlcModel: SdlcModel
  aiTickets: boolean
  points: Point[]
}

export interface ProjectDraft {
  title: string
  description?: string | null
  sdlcModel: SdlcModel
  aiTickets?: boolean
  points?: PointDraft[]
}

export interface ProjectUpdate {
  id: string
  title?: string | null
  description?: string | null
  sdlcModel?: SdlcModel | null
  aiTickets?: boolean | null
}

const BASE = '/api/projects'

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

/** GET /api/projects — list every project (with its points). */
export async function listProjects(): Promise<Project[]> {
  return handle<Project[]>(await fetch(BASE))
}

/** GET /api/projects/:id — a single project. */
export async function getProject(id: string): Promise<Project> {
  return handle<Project>(await fetch(`${BASE}/${id}`))
}

/** GET /api/projects/search?title=... — search projects by title fragment(s). */
export async function searchProjects(title: string[]): Promise<Project[]> {
  const params = new URLSearchParams()
  title.forEach((t) => params.append('title', t))
  return handle<Project[]>(await fetch(`${BASE}/search?${params.toString()}`))
}

/** POST /api/projects — create one or more projects (optionally with points). */
export async function createProjects(projects: ProjectDraft[]): Promise<Project[]> {
  return handle<Project[]>(await fetch(BASE, json('POST', { projects })))
}

/** PATCH /api/projects — update one or more existing projects. */
export async function updateProjects(projects: ProjectUpdate[]): Promise<{ message: string }> {
  return handle<{ message: string }>(await fetch(BASE, json('PATCH', projects)))
}

/** DELETE /api/projects — delete projects (their points cascade). */
export async function deleteProjects(ids: string[]): Promise<{ message: string }> {
  return handle<{ message: string }>(await fetch(BASE, json('DELETE', { ids })))
}

/** /api/projects/:id/points — list / add / update / delete a project's points. */
export const projectPoints = pointsClient(BASE)
