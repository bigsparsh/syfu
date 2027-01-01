import { nextTick, type ObjectDirective } from 'vue'

// Master/detail lists select the clicked record before opening its shared menu.
type Binding = (() => void) | string | undefined
type Target = HTMLElement & { selectItem?: Binding }
function context(event: MouseEvent) {
  const root = event.currentTarget as Target
  const target = event.target as HTMLElement
  if (
    event.defaultPrevented ||
    (event.shiftKey && event.button === 2) ||
    target.closest('input, textarea, select, [contenteditable], [popover], a') ||
    window.getSelection()?.toString()
  )
    return
  const scope = root.selectItem ? root.closest('[data-item-group]') : root
  const findTrigger = () =>
    Array.from(scope?.querySelectorAll<HTMLElement>('[data-menu]') ?? []).find((el) => {
      if (typeof root.selectItem === 'string') {
        return el.closest<HTMLElement>('[data-action-id]')?.dataset.actionId === root.selectItem
      }
      return root.selectItem || el.closest('[data-action-scope]') === root
    })
  if (!scope || (!root.selectItem && !findTrigger())) return
  event.preventDefault()
  event.stopPropagation()
  if (typeof root.selectItem === 'function') root.selectItem()
  void nextTick(() => {
    const trigger = findTrigger()
    trigger?.dispatchEvent(new CustomEvent('open-actions', { detail: event }))
  })
}
export const vActions: ObjectDirective<Target, Binding> = {
  mounted(el, binding) {
    el.dataset.actionScope = ''
    el.selectItem = binding.value
    el.addEventListener('contextmenu', context)
  },
  updated(el, binding) {
    el.selectItem = binding.value
  },
  unmounted(el) {
    el.removeEventListener('contextmenu', context)
  },
}
