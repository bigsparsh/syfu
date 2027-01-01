import { ref } from 'vue'
import { handle } from './pointsApi'

export const names = {
  gmail: 'Gmail',
  photos: 'Photos',
  calendar: 'Calendar',
  drive: 'Drive',
  tasks: 'Google Tasks',
  docs: 'Docs',
  sheets: 'Sheets',
  slides: 'Slides',
}
export type Service = keyof typeof names
export const serviceGroups: { name: string; items: Service[] }[] = [
  { name: 'Mail & planning', items: ['gmail', 'calendar', 'tasks'] },
  { name: 'Files & photos', items: ['drive', 'photos'] },
  { name: 'Documents', items: ['docs', 'sheets', 'slides'] },
]
export const services = serviceGroups.flatMap(group => group.items)
export type Flags = { read: boolean; write: boolean; ai: boolean; memory: boolean; chat: boolean; content: boolean }
export type Account = {
  id: string
  email: string
  auto: boolean
  permissions: Partial<Record<Service, Flags>>
  synced: number
  error: string
}
export type Status = { configured: boolean; accounts: Account[] }
export interface Insight {
  summary: string
  project?: string
  importance?: string
  reply?: string
  transcript?: string
  actions?: { title: string; deadline?: string; start?: string; end?: string }[]
}
export interface Entry {
  id: string
  title: string
  text: string
  sender?: string
  date?: string
  start?: string
  end?: string
  important?: boolean
  attachment?: string
  etag?: string
  analysis?: Insight
  link?: string
  meet?: string
  due?: string
  done?: boolean
  to?: string
  conflict?: boolean
  allDay?: boolean
  attendees?: boolean
}
export const chatContext = ref('')
export async function google<T>(path = '', method = 'GET', body?: unknown) {
  return handle<T>(
    await fetch('/api/google' + path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  )
}
export const accountFilter = ref('')
export function blank() {
  return Object.fromEntries(
    services.map((s) => [s, { read: false, write: false, ai: false, memory: false, chat: false, content: false }]),
  ) as Record<Service, Flags>
}
