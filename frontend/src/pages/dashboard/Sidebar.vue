<template>
  <aside
    v-motion
    class="side-rail h-full grid grid-rows-[auto_minmax(0,1fr)_auto] bg-neutral-950 border-r border-white/10 overflow-hidden fixed top-0 bottom-0 left-0 z-40 w-full lg:static lg:h-full"
    :inert="isMobile && !mobileOpen"
    :initial="{ width: EXPANDED_W + 'px', x: '-100%' }"
    :animate="sidebarAnimate"
    :transition="{ duration: reducedMotion ? 0 : 0.28, ease: [0.32, 0.72, 0, 1] }"
  >
    <!-- Brand -->
    <div class="flex items-center h-[var(--header)] px-4 gap-3 border-b border-white/10 shrink-0">
      <span class="w-8 h-8 shrink-0 flex items-center justify-center bg-accent text-black rounded-lg">
        <Icon name="sparkles" :size="16" />
      </span>
      <span
        v-motion
         :transition="{ duration: reducedMotion ? 0 : 0.18 }"
        class="font-extrabold text-lg tracking-[0.12em] text-white sora whitespace-nowrap"
        :animate="{ opacity: collapsed && !isMobile ? 0 : 1 }"
      >
        SYFU
      </span>
      <button
        class="ml-auto lg:hidden w-7 h-7 flex items-center justify-center rounded-lg bg-neutral-900 text-white"
        aria-label="Close menu"
        @click.prevent="$emit('close')"
      >
        <Icon name="x" :size="14" />
      </button>
    </div>

    <!-- Nav -->
    <nav v-glide="active" aria-label="Main" class="glide overflow-y-auto px-3 py-4">
      <section v-for="group in groups" :key="group.title" :aria-label="group.title"
        class="mb-3 last:mb-0">
        <h2 v-if="!collapsed || isMobile" class="px-3 py-2 text-[10px] font-medium tracking-wide text-zinc-400">
          {{ group.title }}
        </h2>
        <hr v-else class="mx-3 mb-2 border-white/10" />
        <button v-for="item in group.items" :key="item.id"
          :aria-label="item.label" :title="item.label"
          :aria-current="active === item.id ? 'page' : undefined"
          class="nav-link"

          :class="active === item.id ? 'bg-accent/15 text-accent' : 'text-zinc-300 hover:bg-white/5 hover:text-white'"
          @click="onSelect(item.id)">
          <span class="relative w-5 shrink-0 flex justify-center">
            <Icon :name="item.icon" :size="18" />
            <span v-if="item.id === 'chat' && unread" role="status" aria-label="Unread chat reply"
              title="Unread chat reply" class="absolute -right-1 -top-1 size-2.5 bg-blue-500 ring-2 ring-neutral-900"
              style="border-radius: 50%"></span>
          </span>
          <span v-if="!collapsed || isMobile" class="text-[13px] font-medium">{{ item.label }}</span>
        </button>
      </section>
    </nav>

    <!-- Collapse toggle (desktop only; mobile uses the close drawer) -->
    <div class="hidden lg:flex items-center px-3 h-11 shrink-0">
      <button
        class="h-8 w-full flex items-center px-3 gap-3 rounded-lg text-zinc-400 hover:bg-neutral-800"
        :aria-label="collapsed ? 'Expand sidebar' : 'Collapse sidebar'"
        @click.prevent="$emit('toggle')"
      >
        <span class="relative w-5 h-5 shrink-0 flex items-center justify-center">
          <Icon :name="collapsed ? 'expand' : 'collapse'" :size="18" />
        </span>
        <span
          v-motion
          class="flex-1 text-left text-[12px] truncate whitespace-nowrap"
          :animate="{ opacity: collapsed ? 0 : 1 }"
          :transition="{ duration: reducedMotion ? 0 : 0.18 }"
        >
          Collapse
        </span>
      </button>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { reducedMotion } from '../../lib/motion'
import Icon from '../../components/Icon.vue'
import { desktop, screenControls } from '../../lib/desktop'

const EXPANDED_W = 232
const COLLAPSED_W = 76

interface NavItem {
  id: string
  label: string
  icon: string
}

const groups: { title: string; items: NavItem[] }[] = [
  { title: 'Workspace', items: [
    { id: 'home', label: 'Home', icon: 'home' },
    { id: 'chat', label: 'Chat', icon: 'chat' },
    ...(desktop ? [{ id: 'google', label: 'Google', icon: 'inbox' }] : []),
    { id: 'settings', label: 'Settings', icon: 'settings' },
  ] },
  { title: 'Planning', items: [
    { id: 'agendas', label: 'Agendas', icon: 'target' },
    { id: 'projects', label: 'Projects', icon: 'projects' },
    { id: 'tasks', label: 'Tasks', icon: 'tasks' },
    { id: 'suggestions', label: 'Suggestions', icon: 'suggestions' },
  ] },
  { title: 'Schedule', items: [
    { id: 'timetable', label: 'Timetable', icon: 'timetable' },
    { id: 'jobs', label: 'Jobs', icon: 'bell' },
  ] },
  { title: 'Knowledge & insights', items: [
    ...(screenControls ? [{ id: 'timeline', label: 'Timeline', icon: 'activity' }] : []),
    { id: 'memory', label: 'Memory', icon: 'sparkles' },
    { id: 'youtube', label: 'YouTube', icon: 'play' },
    { id: 'analytics', label: 'Analytics', icon: 'analytics' },
  ] },
]

const props = withDefaults(
  defineProps<{ unread?: boolean; collapsed?: boolean; active?: string; mobileOpen?: boolean }>(),
  { collapsed: false, active: 'home', mobileOpen: false },
)

const emit = defineEmits<{ toggle: []; select: [id: string]; close: [] }>()
const onSelect = (id: string) => emit('select', id)

// `isMobile` = below the `lg` breakpoint even, drives the off-canvas drawer.
const isMobile = ref(typeof window !== 'undefined' ? window.innerWidth < 1024 : false)
const onResize = () => {
  isMobile.value = window.innerWidth < 1024
}
window.addEventListener('resize', onResize)
onUnmounted(() => window.removeEventListener('resize', onResize))

// Desktop: width animates between expanded/collapsed, x stays 0.
// Mobile: fixed width drawer that slides in/out via x.
const sidebarAnimate = computed(() => ({
  width: (isMobile.value || !props.collapsed ? EXPANDED_W : COLLAPSED_W) + 'px',
  x: isMobile.value ? (props.mobileOpen ? '0px' : '-100%') : '0px',
}))
</script>
