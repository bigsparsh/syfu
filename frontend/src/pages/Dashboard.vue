<template>
  <div @keydown.esc="mobileOpen = false" class="min-h-screen w-screen flex overflow-x-hidden bg-black lg:h-screen lg:overflow-hidden">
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
    <div class="flex-1 flex flex-col min-w-0">
      <!-- Top bar -->
      <div class="h-12 flex items-center gap-1 sm:gap-3 px-2 sm:px-5 border-b border-white/10 bg-black shrink-0">
        <button
          class="lg:hidden w-7 h-7 shrink-0 flex items-center justify-center border border-white/20 text-white"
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
          v-motion
          class="text-base lg:text-lg font-semibold tracking-tight text-white sora truncate"
          :key="active"
          :initial="{ opacity: 0, y: -8 }"
          :animate="{ opacity: 1, y: 0 }"
          :transition="{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }"
        >
          {{ headerFor(active) }}
        </h1>
        <WorkspaceTools :count="count" @notify="center = !center" @finished="message = $event" />
        <span class="hidden lg:inline text-[11px] text-zinc-400 tabular-nums">{{ today }}</span>
      </div>

      <ReminderBar :center="center" :unread="unread" :message="message"
        @clear="message = ''" @close="center = false" @count="count = $event" />
      <!-- Active view -->
      <div ref="content" :class="{ compact: preferences.compact }" class="workspace-content flex-1 p-3 sm:p-5 min-h-0 overflow-y-auto">
        <HomeView v-if="active === 'home'" class="lg:h-full" />
        <TasksView :key="route.fullPath" v-else-if="active === 'tasks'" class="lg:h-full" />
        <MemoryView :key="route.fullPath" v-else-if="active === 'memory'" />
        <GoogleHub v-else-if="active === 'google'" />
        <SettingsView v-else-if="active === 'settings'" />
        <AgendasView :key="route.fullPath" v-else-if="active === 'agendas'" />
        <ProjectsView :key="route.fullPath" v-else-if="active === 'projects'" class="lg:h-full" />
        <TimetableView :key="route.fullPath" v-else-if="active === 'timetable'" class="lg:h-full" />
        <PlannerView v-else-if="active === 'suggestions'" />
        <AnalyticsView v-else-if="active === 'analytics'" />
        <KeepAlive>
          <ChatView v-if="active === 'chat'" @unread="unread = $event" />
        </KeepAlive>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { preferences } from '../lib/workspace'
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
  memory: 'Memory',
  settings: 'Settings',
  home: 'Home',
  tasks: 'Tasks',
  projects: 'Projects',
  timetable: 'Timetable',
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
