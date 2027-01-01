import { ref, type ObjectDirective } from 'vue'

const preference = matchMedia('(prefers-reduced-motion: reduce)')
export const reducedMotion = ref(preference.matches)
preference.addEventListener('change', () => { reducedMotion.value = preference.matches })

const selected = '[aria-selected="true"], [aria-current="page"], [aria-pressed="true"]'
const previous = new WeakMap<HTMLElement, DOMRect>()
const animations = new WeakMap<HTMLElement, Animation>()

// Measure before Vue switches the active button. Move only its decorative marker,
// leaving text, focus and hit targets in place.
export const glide: ObjectDirective<HTMLElement> = {
  beforeUpdate(el, binding) {
    if (binding.value === binding.oldValue || reducedMotion.value) return
    const old = el.querySelector(selected)
    if (old) previous.set(el, old.getBoundingClientRect())
  },
  updated(el) {
    const from = previous.get(el)
    previous.delete(el)
    if (!from || reducedMotion.value) return
    const item = el.querySelector<HTMLElement>(selected)
    if (!item?.animate) return
    const to = item.getBoundingClientRect()
    if (!from.width || !to.width) return
    const dx = from.left - to.left
    const dy = from.top - to.top
    if (!dx && !dy) return
    animations.get(el)?.cancel()
    const frames = [
      { transform: 'translate(' + dx + 'px,' + dy + 'px) scaleX(' + from.width / to.width + ')' },
      { transform: 'none' },
    ]
    animations.set(el, item.animate(frames, {
      pseudoElement: '::after', duration: 240, easing: 'cubic-bezier(.2,.8,.2,1)',
    }))
  },
}

export const reveal: ObjectDirective<HTMLElement> = {
  updated(el, binding) {
    if (binding.value === binding.oldValue || reducedMotion.value || !el.animate) return
    animations.get(el)?.cancel()
    animations.set(el, el.animate([
      { opacity: .65, translate: '0 4px' },
      { opacity: 1, translate: '0 0' },
    ], { duration: 180, easing: 'ease-out' }))
  },
}
