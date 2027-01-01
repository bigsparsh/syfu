<script setup lang="ts">
import VideoPicks from './VideoPicks.vue'
import GoogleOverview from './GoogleOverview.vue'
import { desktop } from '../../lib/desktop'
import { computed, ref, onUnmounted } from 'vue'
import { today, useWorkspace } from '../../lib/workspace'
import { listTasks, type Task } from '../../lib/tasksApi'
import { listAgendas } from '../../lib/agendaApi'
import { listProjects } from '../../lib/projectsApi'
import { listTimetables, listTimeSlots, type TimeSlot } from '../../lib/timetableApi'

const tasks = ref<Task[]>([])
const schedule = ref<TimeSlot[]>([])
const projects = ref(0),
  goals = ref(0)
const error = ref(''),
  loading = ref(true)
const now = ref(Date.now())
let revision = 0
async function load() {
  const id = ++revision
  try {
    const [items, plans, targets, days, slots] = await Promise.all([
      listTasks(),
      listProjects(),
      listAgendas(),
      listTimetables(),
      listTimeSlots(),
    ])
    if (id !== revision) return
    tasks.value = items
    projects.value = plans.length
    goals.value = targets.length
    const ids = new Set(days.filter((d) => d.dayStartTime.startsWith(today())).map((d) => d.id))
    schedule.value = slots
      .filter((s) => s.table_id && ids.has(s.table_id))
      .sort((a, b) => a.timeFrom.localeCompare(b.timeFrom))
    error.value = ''
  } catch (e) {
    error.value = String(e)
  } finally {
    loading.value = false
  }
}
useWorkspace(load)
let currentDay = today()
const timer = setInterval(() => {
  now.value = Date.now()
  if (currentDay !== today()) {
    currentDay = today()
    void load()
  }
}, 60000)
onUnmounted(() => clearInterval(timer))
const open = computed(() =>
  tasks.value
    .filter((t) => !t.completed)
    .sort((a, b) => (a.deadline || 'z').localeCompare(b.deadline || 'z')),
)
const done = computed(() => tasks.value.length - open.value.length)
const overdue = computed(() =>
  open.value.filter((t) => t.deadline && Date.parse(t.deadline) < now.value),
)
const next = computed(() =>
  open.value.find((t) => !schedule.value.some((s) => s.task_ids.includes(t.id))),
)
</script>
<template>
  <div class="planner">
    <div class="flex justify-between items-center mb-5">
      <h2>Workspace overview</h2>
      <button class="act" @click="load">Refresh</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="loading">Loading workspace…</p>
    <template v-else>
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-2">
        <RouterLink
          v-for="item in [
            { label: 'Open tasks', value: open.length, to: 'tasks' },
            { label: 'Completed', value: done, to: 'tasks' },
            { label: 'Projects', value: projects, to: 'projects' },
            { label: 'Agendas', value: goals, to: 'agendas' },
          ]"
          :key="item.label"
          :to="'/dashboard/' + item.to"
          class="panel hover:border-white"
        >
          <h2>{{ item.label }}</h2>
          <span class="text-4xl tabular-nums sora">{{ item.value }}</span>
        </RouterLink>
      </div>
      <div class="grid md:grid-cols-2 gap-2 mt-2">
        <section class="panel">
          <RouterLink class="float-right underline" to="/dashboard/timetable">Plan day</RouterLink>
          <h2>Today’s schedule</h2>
          <p v-if="!schedule.length">No time slots for today.</p>
          <div class="line" v-for="s in schedule" :key="s.id">
            <time class="tabular-nums text-zinc-400"
              >{{ s.timeFrom.slice(0, 5) }} – {{ s.timeTo.slice(0, 5) }}</time
            >{{ s.title }}
          </div>
        </section>
        <section class="panel">
          <h2>Suggestions</h2>
          <RouterLink v-if="overdue.length" class="line text-amber-200" to="/dashboard/tasks"
            >Review overdue tasks ({{ overdue.length }})</RouterLink
          >
          <RouterLink class="line" v-if="next" to="/dashboard/timetable"
            >Find time today for {{ next.title }} →</RouterLink
          >
          <p v-else>{{ open.length ? 'Every open task has a slot today.' : 'No open tasks.' }}</p>
          <h2 class="mt-7">Open tasks by deadline</h2>
          <RouterLink
            v-for="task in open.slice(0, 6)"
            :key="task.id"
            class="line justify-between"
            to="/dashboard/tasks"
          >
            {{ task.title }}<time>{{ task.deadline?.slice(0, 10) || 'No deadline' }}</time>
          </RouterLink>
        </section>
      </div>
      <GoogleOverview v-if="desktop" />
      <VideoPicks />
    </template>
  </div>
</template>
