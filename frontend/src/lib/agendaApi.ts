// ---------------------------------------------------------------------------
// Typed client for the backend agenda API (proxied through `/api` in dev).
// Mirrors backend/src/syfu/schemas/agenda.py and api/routers/agendas.py.
// ---------------------------------------------------------------------------

import { handle, pointsClient, type Point, type PointDraft } from './pointsApi'

export type { Point, PointDraft, PointUpdate } from './pointsApi'

export type AgendaTimePeriod = 'weekly' | 'monthly' | 'yearly'

export interface Agenda {
  id: string
  createdAt: string
  title: string
  description: string
  timePeriod: AgendaTimePeriod
  /** Project this agenda is associated with (null when unassigned). */
  project_id: string | null
  points: Point[]
}

export interface AgendaDraft {
  title: string
  description: string
  timePeriod: AgendaTimePeriod
  project_id?: string | null
  points?: PointDraft[]
}

export interface AgendaUpdate {
  id: string
  title?: string | null
  description?: string | null
  timePeriod?: AgendaTimePeriod | null
  project_id?: string | null
}

const BASE = '/api/agendas'

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

/** GET /api/agendas — list every agenda (with its points), oldest first. */
export async function listAgendas(): Promise<Agenda[]> {
  return handle<Agenda[]>(await fetch(BASE))
}

/** GET /api/agendas/:id — a single agenda. */
export async function getAgenda(id: string): Promise<Agenda> {
  return handle<Agenda>(await fetch(`${BASE}/${id}`))
}

/** GET /api/agendas/search?title=... — search agendas by title fragment(s). */
export async function searchAgendas(title: string[]): Promise<Agenda[]> {
  const params = new URLSearchParams()
  title.forEach((t) => params.append('title', t))
  return handle<Agenda[]>(await fetch(`${BASE}/search?${params.toString()}`))
}

/** POST /api/agendas — create one or more agendas (optionally with points). */
export async function createAgendas(agendas: AgendaDraft[]): Promise<Agenda[]> {
  return handle<Agenda[]>(await fetch(BASE, json('POST', { agendas })))
}

/** PATCH /api/agendas — update one or more existing agendas. */
export async function updateAgendas(agendas: AgendaUpdate[]): Promise<{ message: string }> {
  return handle<{ message: string }>(await fetch(BASE, json('PATCH', agendas)))
}

/** DELETE /api/agendas — delete agendas (their points cascade). */
export async function deleteAgendas(ids: string[]): Promise<{ message: string }> {
  return handle<{ message: string }>(await fetch(BASE, json('DELETE', { ids })))
}

/** /api/agendas/:id/points — list / add / update / delete an agenda's points. */
export const agendaPoints = pointsClient(BASE)
