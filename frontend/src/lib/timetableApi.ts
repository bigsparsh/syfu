// ---------------------------------------------------------------------------
// Typed client for the backend timetable API (proxied through `/api` in dev).
// Mirrors backend/src/syfu/schemas/timetable.py.
// ---------------------------------------------------------------------------

export interface TimetableDay {
  id: string
  dayStartTime: string
  dayEndTime: string
}

export interface TimeSlot {
  id: string
  timeFrom: string
  timeTo: string
  title: string
  description: string | null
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

/** GET /api/timetables — list every timetable day. */
export async function listTimetables(): Promise<TimetableDay[]> {
  return handle<TimetableDay[]>(await fetch('/api/timetables'))
}

/** GET /api/time-slots — list every time slot. */
export async function listTimeSlots(): Promise<TimeSlot[]> {
  return handle<TimeSlot[]>(await fetch('/api/time-slots'))
}
