import { computed, ref } from 'vue'
import { handle } from './pointsApi'

export interface Alert {
  id: string
  title: string
  kind: string
  at: string
  original: string
  job: string | null
  repeat: string
  route: string
  status: 'due' | 'queued' | 'snoozed' | 'dismissed'
}

export const alerts = ref<Alert[]>([])
export const due = computed(() => alerts.value.filter(a => a.status === 'due'))
export const upcoming = computed(() => alerts.value.filter(a => ['queued', 'snoozed'].includes(a.status)))
export const problem = ref('')
export const permission = ref('Notification' in window ? Notification.permission : 'unsupported')
export const desktopAlerts = ref(false)
try { desktopAlerts.value = localStorage.getItem('syfu.desktopAlerts') === 'on' } catch { /* optional */ }

export async function toggleDesktop() {
  if (!('Notification' in window)) return
  if (!desktopAlerts.value) permission.value = await Notification.requestPermission()
  desktopAlerts.value = !desktopAlerts.value && permission.value === 'granted'
  try { localStorage.setItem('syfu.desktopAlerts', desktopAlerts.value ? 'on' : 'off') } catch { /* session only */ }
}

export function localTime(date: Date) {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 19)
}

export function formatTime(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

let generation = 0
let alarm: number | undefined
let announced = new Set<string>()

function notify() {
  const fresh = due.value.filter(a => !announced.has(a.id + a.at))
  announced = new Set(due.value.map(a => a.id + a.at))
  if (!fresh.length || !desktopAlerts.value || permission.value !== 'granted') return
  const first = fresh[0]!
  try {
    const pop = new Notification(fresh.length === 1 ? first.kind : fresh.length + ' SYFU reminders', {
      body: fresh.slice(0, 3).map(a => a.title).join(' · '), tag: 'syfu-' + first.id,
    })
    pop.onclick = () => { window.focus(); location.hash = '/dashboard/jobs'; pop.close() }
  } catch { problem.value = 'Desktop delivery unavailable. In-app alerts are still on.' }
}

export async function refreshJobs() {
  const current = ++generation
  try {
    const rows = await handle<Alert[]>(await fetch('/api/jobs', { cache: 'no-store' }))
    if (current !== generation) return
    alerts.value = rows
    problem.value = ''
    notify()
    const first = upcoming.value[0]
    clearTimeout(alarm)
    if (first) {
      const ms = Date.parse(first.at) - Date.now()
      if (ms < 30000) alarm = window.setTimeout(refreshJobs, Math.max(200, ms + 60))
    }
  } catch {
    if (current === generation) problem.value = 'Could not refresh alerts. Retrying automatically.'
  }
}

export function stopJobs() {
  generation++
  clearTimeout(alarm)
}

export async function changeJob(path: string, method = 'POST', body?: object) {
  try {
    await handle(await fetch('/api/jobs' + path, {
      method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body),
    }))
    await refreshJobs()
    return true
  } catch (e) {
    problem.value = e instanceof Error ? e.message : 'Could not update alert.'
    return false
  }
}
