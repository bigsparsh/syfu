import { reactive, onMounted, onUnmounted } from 'vue'

const defaults = { start: '09:00', end: '17:00', compact: false, collapsed: false }
export const preferences = reactive({ ...defaults })
try {
  const saved = JSON.parse(localStorage.getItem('syfu.preferences') || '{}')
  if (saved.start < saved.end && /^\d\d:\d\d$/.test(saved.start) && /^\d\d:\d\d$/.test(saved.end)) {
    Object.assign(preferences, saved)
  }
} catch {
  /* use defaults */
}

export function savePreferences(next: typeof defaults) {
  localStorage.setItem('syfu.preferences', JSON.stringify(next))
  Object.assign(preferences, next)
}

export function today() {
  const now = new Date()
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}

const events = new EventTarget()
export function invalidate() {
  events.dispatchEvent(new Event('change'))
}
export function useWorkspace(load: () => Promise<void>) {
  onMounted(() => {
    events.addEventListener('change', load)
    void load()
  })
  onUnmounted(() => events.removeEventListener('change', load))
}
