<template>
  <div @keydown.esc="mobileOpen = false" class="app-shell bg-black">
    <!-- Retractable sidebar (drawer on mobile) -->
    <Sidebar
      class="h-full"
      :unread="unread"
      :collapsed="collapsed"
      :active="active"
      :mobile-open="mobileOpen"
      @toggle="collapsed = !collapsed"
      @select="onSelect"
      @close="mobileOpen = false"
    />

    <!-- Mobile backdrop -->
    <transition name="fade">
      <div
        v-if="mobileOpen"
        class="fixed inset-0 z-30 bg-black/70 lg:hidden"
        @click="mobileOpen = false"
      ></div>
    </transition>

    <!-- Main area -->
    <div class="workspace">
      <!-- Top bar -->
      <div class="workspace-header">
        <button
          class="lg:hidden w-7 h-7 shrink-0 flex items-center justify-center rounded-lg bg-neutral-900 text-white"
          aria-label="Open menu"
          @click="mobileOpen = true"
        >
          <span
            v-if="unread"
            class="absolute size-2 bg-blue-500 translate-x-2 -translate-y-2"
            style="border-radius: 50%"
          ></span>
          <Icon name="menu" :size="16" />
        </button>
        <h1
          class="page-title truncate"
          :key="active"
        >
          {{ headerFor(active) }}
        </h1>
        <WorkspaceTools :count="count" @notify="center = !center" @finished="message = $event" />
        <span class="hidden lg:inline text-[11px] text-zinc-400 tabular-nums">{{ today }}</span>
      </div>

      <RouterLink v-if="captureStatus" to="/dashboard/settings?section=screens"
      class="flex justify-center gap-2 items-center text-sm py-2 bg-accent/15 text-accent">
      <span class="rounded-full size-2 bg-red-400"></span>{{ captureStatus }} · Screen privacy
    </RouterLink>
    <ReminderBar :center="center" :unread="unread" :message="message"
        @clear="message = ''" @close="center = false" @count="count = $event" />
      <!-- Active view -->
      <div ref="content" :class="{ compact: preferences.compact }" class="workspace-content flex-1 min-h-0 overflow-y-auto">
        <main v-reveal="route.fullPath" class="content-grid" :data-page="active">
        <HomeView v-if="active === 'home'" />
        <JobsView v-else-if="active === 'jobs'" />
        <TasksView :key="route.fullPath" v-else-if="active === 'tasks'" class="lg:h-full" />
        <ScreenTimeline v-else-if="active === 'timeline' && screenControls" />
        <MemoryView :key="route.fullPath" v-else-if="active === 'memory'" />
        <GoogleHub v-else-if="active === 'google'" />
        <SettingsView v-else-if="active === 'settings'" />
        <AgendasView :key="route.fullPath" v-else-if="active === 'agendas'" />
        <ProjectsView :key="route.fullPath" v-else-if="active === 'projects'" class="lg:h-full" />
        <TimetableView :key="route.fullPath" v-else-if="active === 'timetable'" />
        <VideoPicks v-else-if="active === 'youtube'" library />
        <PlannerView v-else-if="active === 'suggestions'" />
        <AnalyticsView v-else-if="active === 'analytics'" />
        <KeepAlive>
          <ChatView v-if="active === 'chat'" @unread="unread = $event" />
        </KeepAlive>
        </main>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'
import { screenControls } from '../lib/desktop'
const captureStatus = ref('')
let screenTimer: number
async function indicator() {
  try {
    const res = await fetch('/api/desktop/screens/indicator', {cache:'no-store'})
    if (!res.ok) throw Error()
    const state = await res.json()
    captureStatus.value = state.enabled ? state.status : ''
  } catch {
    if (captureStatus.value) captureStatus.value = 'Capture status unavailable'
  }
}
onMounted(() => {
  if (!screenControls) return
  void indicator()
  screenTimer = window.setInterval(indicator, 3000)
  window.addEventListener('screen-status',indicator)
})
onUnmounted(() => {
  window.clearInterval(screenTimer)
  window.removeEventListener('screen-status',indicator)
})
import { useRoute, useRouter } from 'vue-router'
import { preferences } from '../lib/workspace'
import JobsView from './dashboard/JobsView.vue'
import ScreenTimeline from './dashboard/ScreenTimeline.vue'
import MemoryView from './dashboard/MemoryView.vue'
import GoogleHub from './dashboard/GoogleHub.vue'
import SettingsView from './dashboard/SettingsView.vue'
import AgendasView from './dashboard/AgendasView.vue'
import Sidebar from './dashboard/Sidebar.vue'
import HomeView from './dashboard/HomeView.vue'
import ChatView from './dashboard/ChatView.vue'
import TasksView from './dashboard/TasksView.vue'
import ProjectsView from './dashboard/ProjectsView.vue'
import TimetableView from './dashboard/TimetableView.vue'
import VideoPicks from './dashboard/VideoPicks.vue'
import PlannerView from './dashboard/PlannerView.vue'
import AnalyticsView from './dashboard/AnalyticsView.vue'
import WorkspaceTools from './dashboard/WorkspaceTools.vue'
const center = ref(false)
const message = ref('')
const count = ref(0)
import ReminderBar from './dashboard/ReminderBar.vue'
import Icon from '../components/Icon.vue'

const unread = ref(false)
const collapsed = ref(preferences.collapsed)
const mobileOpen = ref(false)

const route = useRoute()
const router = useRouter()
const content = ref<HTMLElement>()
watch(() => route.fullPath, () => {
  mobileOpen.value = false
  center.value = false
  content.value?.scrollTo(0, 0)
  window.scrollTo(0, 0)
})
const active = computed(() => String(route.params.section || 'home'))
const onSelect = (id: string) => {
  void router.push('/dashboard/' + id)
  mobileOpen.value = false
}

const titles: Record<string, string> = {
  google: 'Google Workspace',
  agendas: 'Agendas',
  timeline: 'Screenshot timeline',
  memory: 'Memory',
  settings: 'Settings',
  home: 'Home',
  jobs: 'Jobs',
  tasks: 'Tasks',
  projects: 'Projects',
  timetable: 'Timetable',
  youtube: 'YouTube',
  suggestions: 'Suggestions',
  chat: 'Chat',
  analytics: 'Analytics',
}

const headerFor = (id: string) => titles[id] ?? 'Home'

const today = computed(() =>
  new Date().toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  }),
)
</script>
