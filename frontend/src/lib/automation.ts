import { handle } from './pointsApi'
export function automation<T>(path: string, method = 'GET', data?: unknown) {
  return fetch('/api/automation/' + path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }).then(handle<T>)
}
export interface Block {
  id: string
  title: string
  start: string
  end: string
  deadline: string | null
}
export interface Plan {
  planned: Block[]
  skipped: string[]
  start: string
  end: string
}
export interface Report {
  projects: Record<string, number>
  days: { day: string; minutes: number; completed: number }[]
  finished: string[]
  due: { title: string; completed: boolean }[]
}
