import { ref } from 'vue'
import { handle } from './pointsApi'

export type Block = { name: string; start: string; end: string }
export type Move = { id: string; q: number | null; estimate: number | null }
export type Item = {
  id: string
  title: string
  done: boolean
  estimate: number | null
  minutes: number
}
export type Settings = {
  weekday: Block[]
  weekend: Block[]
  rollover: boolean
  balance: boolean
  notify: boolean
}
export interface Board {
  day: string
  enabled: boolean
  active: number | null
  settings: Settings
  goals: string[]
  counts: number[]
  assigned: Record<string, string>
  fixedIds: string[]
  blocks: {
    remaining: number
    items: Item[]
    fixed: { id: string; title: string; start: string; end: string }[]
  }[]
}
export interface Tick {
  enabled: boolean
  day: string
  active: number | null
  minutes: number
  notify: boolean
  name: string
}
export const quarterNow = ref<Tick>()
export async function quarterApi<T>(path: string, method = 'GET', body?: unknown) {
  return handle<T>(
    await fetch('/api/quarters' + path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  )
}
export function templateKey(day: string) {
  return [0, 6].includes(new Date(day + 'T12:00:00').getDay()) ? 'weekend' : 'weekday'
}
