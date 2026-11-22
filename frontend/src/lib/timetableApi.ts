// ---------------------------------------------------------------------------
// Typed client for the backend timetable API (proxied through `/api` in dev).
// Mirrors backend/src/syfu/schemas/timetable.py.
// ---------------------------------------------------------------------------

export interface TimeSlot {
  id: string
  timeFrom: string
  timeTo: string
  title: string
  description: string | null
  /** Timetable day this slot belongs to (null for unassigned slots). */
  table_id: string | null
  /** Tasks associated with this slot (empty when unassigned). */
  task_ids: string[]
}

export interface TimeSlotDraft {
  timeFrom: string
  timeTo: string
  title: string
  description?: string | null
  table_id?: string | null
  task_ids?: string[]
}

export interface TimeSlotUpdate {
  id: string
  timeFrom?: string | null
  timeTo?: string | null
  title?: string | null
  description?: string | null
  table_id?: string | null
  task_ids?: string[] | null
}

export interface TimetableDay {
  id: string
  dayStartTime: string
  dayEndTime: string
  slots: TimeSlot[]
}

export interface TimetableDraft {
  dayStartTime: string
  dayEndTime: string
  slots?: TimeSlotDraft[]
}

export interface TimetableUpdate {
  id: string
  dayStartTime?: string | null
  dayEndTime?: string | null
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

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

/** GET /api/timetables — list every timetable day. */
export async function listTimetables(): Promise<TimetableDay[]> {
  return handle<TimetableDay[]>(await fetch('/api/timetables'))
}

/** GET /api/timetables/:id — a single timetable day with its slots. */
export async function getTimetable(id: string): Promise<TimetableDay> {
  return handle<TimetableDay>(await fetch(`/api/timetables/${id}`))
}

/** POST /api/timetables — create one or more timetable days (optionally with slots). */
export async function createTimetables(timetables: TimetableDraft[]): Promise<TimetableDay[]> {
  return handle<TimetableDay[]>(await fetch('/api/timetables', json('POST', { timetables })))
}

/** PATCH /api/timetables — update one or more timetable days. */
export async function updateTimetables(timetables: TimetableUpdate[]): Promise<{ message: string }> {
  return handle<{ message: string }>(await fetch('/api/timetables', json('PATCH', timetables)))
}

/** DELETE /api/timetables — delete timetable days (their slots cascade). */
export async function deleteTimetables(ids: string[]): Promise<{ message: string }> {
  return handle<{ message: string }>(await fetch('/api/timetables', json('DELETE', { ids })))
}

/** GET /api/timetables/:id/slots — the time slots of one timetable day. */
export async function listTimetableSlots(id: string): Promise<TimeSlot[]> {
  return handle<TimeSlot[]>(await fetch(`/api/timetables/${id}/slots`))
}

/** GET /api/time-slots — list every time slot. */
export async function listTimeSlots(): Promise<TimeSlot[]> {
  return handle<TimeSlot[]>(await fetch('/api/time-slots'))
}

/** GET /api/time-slots/:id — a single time slot. */
export async function getTimeSlot(id: string): Promise<TimeSlot> {
  return handle<TimeSlot>(await fetch(`/api/time-slots/${id}`))
}

/** POST /api/time-slots — create one or more time slots (optionally with task_ids). */
export async function createTimeSlots(timeSlots: TimeSlotDraft[]): Promise<TimeSlot[]> {
  return handle<TimeSlot[]>(await fetch('/api/time-slots', json('POST', { timeSlots })))
}

/** PATCH /api/time-slots — update one or more time slots (including task_ids). */
export async function updateTimeSlots(timeSlots: TimeSlotUpdate[]): Promise<{ message: string }> {
  return handle<{ message: string }>(await fetch('/api/time-slots', json('PATCH', timeSlots)))
}

/** DELETE /api/time-slots — delete time slots by their ids. */
export async function deleteTimeSlots(ids: string[]): Promise<{ message: string }> {
  return handle<{ message: string }>(await fetch('/api/time-slots', json('DELETE', { ids })))
}
