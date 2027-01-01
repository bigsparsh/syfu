<script setup lang="ts">
import Icon from '../../components/Icon.vue'
import VideoPicks from './VideoPicks.vue'
import GoogleOverview from './GoogleOverview.vue'
import { desktop } from '../../lib/desktop'
import { watch, computed, ref, onUnmounted } from 'vue'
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
const widgets = ['Overview', 'Schedule', 'Suggestions', ...(desktop ? ['Google'] : []), 'Videos']
const order = ref([...widgets])
const hidden = ref<string[]>([])
const edit = ref(false)
const dragging = ref('')
const layoutError = ref('')
try {
  const saved = JSON.parse(localStorage.getItem('syfu.widgets') || '{}')
  if (Array.isArray(saved.order)) {
    order.value = [...new Set<string>([...saved.order, ...widgets])].filter(w => widgets.includes(w))
  }
  if (Array.isArray(saved.hidden)) hidden.value = widgets.filter(w => saved.hidden.includes(w))
} catch { /* use defaults */ }
watch([order, hidden], () => {
  try {
    localStorage.setItem('syfu.widgets', JSON.stringify({order: order.value, hidden: hidden.value}))
  } catch { layoutError.value = 'Changes will only last for this session.' }
}, { deep: true })
function move(widget: string, to: number) {
  const from = order.value.indexOf(widget)
  if (from < 0 || to < 0 || to >= order.value.length) return
  order.value.splice(from, 1)
  order.value.splice(to, 0, widget)
}
</script>
<template>
  <div class="planner">
    <div class="flex flex-wrap gap-2 items-center mb-5">
      <h2>Workspace overview</h2>
      <button class="act ml-auto" :aria-expanded="edit" @click="edit = !edit">{{ edit ? 'Done' : 'Customize' }}</button>
      <button class="act" @click="load">Refresh</button>
    </div>
    <section v-if="edit" class="panel mb-3">
      <h2>Home widgets</h2>
      <p>Drag to reorder or use the arrows. Uncheck a widget to hide it.</p>
      <div v-for="(w,i) in order" :key="w" class="line" draggable="true"
        @dragstart="dragging = w" @dragend="dragging = ''" @dragover.prevent @drop.prevent="move(dragging, i)">
        <label class="grow cursor-grab"><input type="checkbox" :checked="!hidden.includes(w)"
          @change="hidden = hidden.includes(w) ? hidden.filter(x => x !== w) : [...hidden,w]" /> {{ w }}</label>
        <button class="act" :aria-label="'Move ' + w + ' up'" :disabled="!i" @click="move(w,i-1)">↑</button>
        <button class="act" :aria-label="'Move ' + w + ' down'" :disabled="i === order.length-1" @click="move(w,i+1)">↓</button>
      </div>
      <button class="act" @click="order = [...widgets]; hidden = []">Reset layout</button>
    </section>
    <p v-if="layoutError">{{ layoutError }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="loading">Loading workspace…</p>
    <div v-else class="grid md:grid-cols-2 gap-3">
      <template v-for="w in order.filter(x => !hidden.includes(x))" :key="w">
      <div v-if="w === 'Overview'" class="col-span-full grid grid-cols-2 lg:grid-cols-4 gap-2">
        <RouterLink
          v-for="item in [
            { label: 'Open tasks', icon: 'tasks', color: 'text-accent', value: open.length, to: 'tasks' },
            { label: 'Completed', icon: 'check', color: 'text-emerald-300', value: done, to: 'tasks' },
            { label: 'Projects', icon: 'projects', color: 'text-sky-300', value: projects, to: 'projects' },
            { label: 'Agendas', icon: 'target', color: 'text-amber-200', value: goals, to: 'agendas' },
          ]"
          :key="item.label"
          :to="'/dashboard/' + item.to"
          class="panel metric"
        >
          <h2 class="flex items-center justify-between gap-1">
            {{ item.label }}
            <Icon :name="item.icon" :class="item.color" :size="18" />
          </h2>
          <span class="text-4xl tabular-nums sora font-semibold tracking-tight">{{ item.value }}</span>
        </RouterLink>
      </div>
        <section v-else-if="w === 'Schedule'" class="panel">
          <RouterLink class="float-right underline" to="/dashboard/timetable">Plan day</RouterLink>
          <h2>Today’s schedule</h2>
          <p v-if="!schedule.length">No time slots for today.</p>
          <div class="line" v-for="s in schedule" :key="s.id">
            <time class="tabular-nums text-zinc-400"
              >{{ s.timeFrom.slice(0, 5) }} – {{ s.timeTo.slice(0, 5) }}</time
            >{{ s.title }}
          </div>
        </section>
        <section v-else-if="w === 'Suggestions'" class="panel">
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
      <div v-else-if="w === 'Google'" class="col-span-full"><GoogleOverview /></div>
      <div v-else class="col-span-full"><VideoPicks /></div>
      </template>
      <p v-if="hidden.length === widgets.length">Choose Customize to show widgets.</p>
    </div>
  </div>
</template>

<style scoped>
.metric h2 {
  font-family: inherit;
  font-size: 14px;
  color: var(--color-zinc-300);
}
.planner a.metric:hover {
  border-color: var(--color-accent);
  background: var(--color-neutral-900);
  text-decoration: none;
}
</style>
