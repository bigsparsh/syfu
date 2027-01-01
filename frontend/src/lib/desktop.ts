import { handle } from './pointsApi'
export let screenControls = false
export const desktop = document.documentElement.hasAttribute('data-desktop')
export const allowed = (k: string) =>
  ['syfu.appearance', 'syfu.widgets', 'syfu.preferences', 'syfu.chat.threads.v1', 'syfu.chat.active.v1', 'syfu.welcome'].includes(k) ||
  k.startsWith('syfu.reminder.')
export async function boot() {
  const state = await handle<{ screenControls: boolean; restore: Record<string, string> | null; workspace: string }>(
    await fetch('/api/desktop'),
  )
  screenControls = !!state.screenControls
  if (state.restore) {
    for (const key of Object.keys(localStorage).filter(allowed)) localStorage.removeItem(key)
    for (const [key, value] of Object.entries(state.restore))
      if (allowed(key)) localStorage.setItem(key, value)
    const ack = await fetch('/api/desktop/restored', { method: 'POST' })
    if (!ack.ok) throw Error('Restore failed')
    location.reload()
    return false
  }
  sessionStorage.setItem('workspace', state.workspace)
  setInterval(() => void fetch('/api/health').catch(() => {}), 45000)
  return true
}
export async function downloadBackup() {
  const data = Object.fromEntries(
    Object.keys(localStorage)
      .filter(allowed)
      .map((k) => [k, localStorage.getItem(k)]),
  )
  const res = await fetch('/api/desktop/backup', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) throw Error('Could not create backup. Check disk space and workspace size.')
  const url = URL.createObjectURL(await res.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = 'SYFU-' + new Date().toISOString().slice(0, 10) + '.zip'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}
