import { reactive, watch } from 'vue'

export const accents = { Periwinkle: ['#b3bdff', '#4346ae'], Mint: ['#83e5cb', '#086754'],
  Peach: ['#ffbc98', '#963c14'], Rose: ['#ffadd0', '#a02159'] }
export const appearance = reactive({ mode: 'dark', accent: 'Periwinkle' as keyof typeof accents })
try {
  const data = JSON.parse(localStorage.getItem('syfu.appearance') || '{}')
  if (['dark', 'light', 'system'].includes(data.mode)) appearance.mode = data.mode
  if (Object.hasOwn(accents, data.accent)) appearance.accent = data.accent
} catch { /* use defaults */ }
const scheme = matchMedia('(prefers-color-scheme: light)')
function apply() {
  const root = document.documentElement
  const light = appearance.mode === 'light' || (appearance.mode === 'system' && scheme.matches)
  root.dataset.theme = light ? 'light' : 'dark'
  root.style.setProperty('--color-accent', accents[appearance.accent][light ? 1 : 0]!)
}
scheme.addEventListener('change', apply)
watch(appearance, () => {
  apply()
  try { localStorage.setItem('syfu.appearance', JSON.stringify(appearance)) } catch { /* session only */ }
}, { immediate: true })
