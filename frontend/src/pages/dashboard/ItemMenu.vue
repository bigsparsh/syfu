<script setup lang="ts">
import { ref, onBeforeUnmount, onDeactivated } from 'vue'

defineProps<{ label: string; inline?: boolean }>()
const trigger = ref<HTMLButtonElement>()
const panel = ref<HTMLElement>()
const expanded = ref(false)

function items() {
  return Array.from(panel.value!.querySelectorAll<HTMLButtonElement>('button:enabled'))
}
function close(restore = false) {
  if (panel.value?.matches(':popover-open')) panel.value.hidePopover()
  expanded.value = false
  window.removeEventListener('resize', dismiss)
  document.removeEventListener('wheel', dismiss, true)
  if (restore) trigger.value?.focus({ preventScroll: true })
}
function dismiss(event: Event) {
  if (event.type === 'resize' || !panel.value?.contains(event.target as Node)) close()
}
function open(event?: MouseEvent) {
  const menu = panel.value
  if (!menu || !trigger.value) return
  const rect = trigger.value.getBoundingClientRect()
  const pointer = event && (event.clientX || event.clientY)
  menu.showPopover()
  expanded.value = true
  const x = pointer ? event.clientX : rect.right - menu.offsetWidth
  const y = pointer ? event.clientY : rect.bottom + 4
  menu.style.left = Math.max(8, Math.min(x, innerWidth - menu.offsetWidth - 8)) + 'px'
  menu.style.top =
    Math.max(
      8,
      y + menu.offsetHeight + 8 <= innerHeight
        ? y
        : (pointer ? y : rect.top) - menu.offsetHeight - 4,
    ) + 'px'
  for (const button of menu.querySelectorAll('button')) {
    button.setAttribute('role', 'menuitem')
    button.tabIndex = -1
  }
  ;(items()[0] ?? menu).focus({ preventScroll: true })
  window.addEventListener('resize', dismiss)
  document.addEventListener('wheel', dismiss, true)
}
function keydown(e: KeyboardEvent) {
  if (e.key === 'Escape' || e.key === 'Tab') {
    if (e.key === 'Escape') e.preventDefault()
    e.stopPropagation()
    close(true)
    return
  }
  const buttons = items()
  const i = buttons.indexOf(document.activeElement as HTMLButtonElement)
  const positions: Record<string, number> = {
    ArrowDown: i + 1,
    ArrowUp: i - 1,
    Home: 0,
    End: buttons.length - 1,
  }
  const index = positions[e.key]
  if (index === undefined) return
  e.preventDefault()
  e.stopPropagation()
  buttons[(index + buttons.length) % buttons.length]?.focus()
}
onBeforeUnmount(() => close())
onDeactivated(() => close())
</script>

<template>
  <slot v-if="inline" />
  <template v-else>
    <button
      ref="trigger"
      type="button"
      data-menu
      class="more-actions"
      aria-haspopup="menu"
      :aria-expanded="expanded"
      :aria-label="label + ' actions'"
      :title="label + ' actions'"
      @click.stop="open()"
      @open-actions="open(($event as CustomEvent).detail)"
      @keydown.down.prevent="open()"
      @keydown.shift.f10.prevent="open()"
    >
      <svg width="18" height="18" viewBox="0 0 18 18" fill="currentColor" aria-hidden="true">
        <circle v-for="x in [3, 9, 15]" :key="x" :cx="x" cy="9" r="1.5" />
      </svg>
    </button>
    <div
      ref="panel"
      popover="auto"
      role="menu"
      tabindex="-1"
      :aria-label="label + ' actions'"
      class="item-menu"
      @keydown="keydown"
      @click.stop
      @click.capture="($event.target as Element).closest('button:enabled') && close(true)"
      @toggle="!panel?.matches(':popover-open') && close()"
    >
      <slot />
    </div>
  </template>
</template>

<style scoped>
.more-actions {
  display: inline-grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex: none;
  border-radius: 9px;
  color: var(--color-zinc-400);
  cursor: pointer;
}
.more-actions:hover,
.more-actions[aria-expanded='true'] {
  color: var(--color-accent);
  background: var(--control);
}
.item-menu {
  position: fixed;
  inset: auto;
  margin: 0;
  padding: 5px;
  width: min(210px, calc(100vw - 16px));
  max-height: calc(100dvh - 16px);
  overflow: auto;
  background: var(--surface);
  border: 1px solid var(--stroke);
  border-radius: 13px;
  color: var(--color-white);
  box-shadow:
    0 12px 40px #0003,
    0 3px 8px #0002;
}
.item-menu :deep(button) {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  width: 100%;
  background: transparent;
  color: inherit;
  text-align: left;
  font-size: 13px;
  font-weight: 500;
  border: 0;
  border-radius: 8px;
  padding: 9px 12px;
  min-height: 36px;
}
.item-menu :deep(button.danger) {
  color: var(--color-red-400);
}
.item-menu :deep(button:is(:hover, :focus-visible)) {
  background: var(--control);
  outline: none;
}
@media (prefers-reduced-motion: no-preference) {
  .item-menu:popover-open {
    animation: menu-in 0.13s ease-out;
  }
  @keyframes menu-in {
    from {
      opacity: 0;
      transform: translateY(3px);
    }
  }
}
</style>
