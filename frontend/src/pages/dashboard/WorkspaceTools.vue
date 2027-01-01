<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import Icon from '../../components/Icon.vue'
import { desktop } from '../../lib/desktop'
import { invalidate } from '../../lib/workspace'
import { listProjects } from '../../lib/projectsApi'
import { listAgendas } from '../../lib/agendaApi'
import { listTimeSlots } from '../../lib/timetableApi'
import { createTasks, listTasks } from '../../lib/tasksApi'
import { handle } from '../../lib/pointsApi'

const props = defineProps<{ count: number }>()
const emit = defineEmits<{ notify: []; finished: [message: string] }>()
const router = useRouter()
const dialog = ref<HTMLDialogElement>()
type Mode = 'Search' | 'Quick capture' | 'Focus' | 'Shortcuts'
const showing = ref(false)
const mode = ref<Mode>('Search')
const query = ref('')
const title = ref('')
const idea = ref(false)
const busy = ref(false)
const error = ref('')
const index = ref(0)
const pages = ['Home', 'Tasks', 'Projects', 'Agendas', 'Timetable', 'Chat', 'Suggestions',
  'Memory', 'Analytics', 'Settings', 'YouTube', 'Jobs', ...(desktop ? ['Google'] : [])]
type Result = { label: string; group: string; run: () => void }
const records = ref<Result[]>([])
const commands: Result[] = [
  ...(['Quick capture', 'Focus', 'Shortcuts'] as const).map(label =>
    ({ label, group: 'Action', run: () => open(label) })),
  ...pages.map(label => ({ label, group: 'Page', run: () => go(label.toLowerCase()) })),
]
const results = computed(() => [...commands, ...records.value].filter(r =>
  (r.label + ' ' + r.group).toLowerCase().includes(query.value.trim().toLowerCase())))
function go(page: string, id?: string, table?: string) {
  dialog.value?.close()
  void router.push({ path: '/dashboard/' + page, query: { id, table } })
}
let version = 0
async function search() {
  const ticket = ++version
  records.value = []
  const sources = [
    ['tasks', listTasks()], ['projects', listProjects()], ['agendas', listAgendas()],
    ['timetable', listTimeSlots()],
    ['memory', fetch('/api/memory').then(handle<{notes: {id:string; title:string}[]}>).then(r => r.notes)],
  ] as const
  await Promise.all(sources.map(async ([page, request]) => {
    try {
      const rows = await request
      if (ticket !== version) return
      records.value.push(...rows.map(row => ({
        label: row.title, group: page,
        run: () => go(page, row.id, 'table_id' in row ? row.table_id ?? '' : undefined),
      })))
    } catch {
      if (ticket === version) error.value += ' Could not search ' + page + '.'
    }
  }))
}
function open(next: Mode) {
  if (busy.value || (document.querySelector('dialog[open]') && !dialog.value?.open)) return
  version++
  showing.value = true
  mode.value = next
  query.value = error.value = ''
  index.value = 0
  if (next === 'Search') void search()
  void nextTick(() => {
    dialog.value?.showModal()
    dialog.value?.querySelector('input')?.focus()
  })
}
watch(query, () => index.value = 0)
function move(step: number) {
  const n = results.value.length
  if (!n) return
  index.value = (index.value + step + n) % n
  document.getElementById('result-' + index.value)?.scrollIntoView({ block: 'nearest' })
}
async function save() {
  const text = title.value.trim()
  if (!text || busy.value) return
  busy.value = true
  try {
    if (idea.value) await handle(await fetch('/api/memory', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: text, body: text }),
    }))
    else await createTasks([{ title: text }])
    title.value = ''
    invalidate()
    dialog.value?.close()
    emit('finished', idea.value ? 'Idea saved in Memory' : 'Task added')
  } catch (e) { error.value = String(e) }
  finally { busy.value = false }
}

const minutes = ref(25)
const rest = ref(false)
const seconds = ref(1500)
import { changeJob, localTime } from '../../lib/jobs'
const end = ref(0)
watch(end, (next, old) => {
  if (next) void changeJob('?focus=true', 'POST', {
    title: rest.value ? 'Break complete' : 'Focus complete · Take a five-minute break',
    at: localTime(new Date(next)),
  })
  else if (old > Date.now()) void changeJob('/focus', 'DELETE')
})
const clock = computed(() => String(Math.floor(seconds.value / 60)).padStart(2, '0') +
  ':' + String(seconds.value % 60).padStart(2, '0'))
function reset() {
  end.value = 0
  seconds.value = (rest.value ? 5 : minutes.value) * 60
}
watch(minutes, reset)
const timer = setInterval(() => {
  if (!end.value) return
  seconds.value = Math.max(0, Math.ceil((end.value - Date.now()) / 1000))
  if (!seconds.value) {
    emit('finished', rest.value ? 'Break complete' : 'Focus complete · Take a five-minute break')
    rest.value = !rest.value
    reset()
  }
}, 500)
const shortcuts = [
  ['Ctrl K', 'Search pages, actions and titles'], ['Ctrl N or Alt N', 'Quick capture'],
  ['Alt F', 'Focus timer'], ['Alt B', 'Notifications'], ['Alt 1–9', pages.slice(0,9).join(', ')],
  ['Ctrl /', 'Shortcuts'], ['Esc', 'Close dialog'],
]
function key(e: KeyboardEvent) {
  if (e.defaultPrevented || e.repeat || e.isComposing || e.shiftKey) return
  const k = e.key.toLowerCase()
  if ((e.ctrlKey || e.metaKey) && ['n','k','/'].includes(k)) {
    e.preventDefault()
    open(k === 'k' ? 'Search' : k === '/' ? 'Shortcuts' : 'Quick capture')
  } else if (e.altKey && !e.ctrlKey && !e.metaKey && !document.querySelector('dialog[open]')) {
    const page = pages[Number(k) - 1]
    if (!page && !['n','f','b'].includes(k)) return
    e.preventDefault()
    if (page) go(page.toLowerCase())
    else if (k === 'b') emit('notify')
    else open(k === 'n' ? 'Quick capture' : 'Focus')
  }
}
window.addEventListener('keydown', key)
onUnmounted(() => { clearInterval(timer); window.removeEventListener('keydown', key) })
</script>
<template>
  <div class="tool-grid">
    <button class="tool search-trigger" aria-label="Command palette" title="Search (Ctrl K)" @click="open('Search')">
      <Icon name="search" /><span class="hidden md:inline">Search <kbd>Ctrl K</kbd></span>
    </button>
    <button class="tool" aria-label="Quick capture" title="Quick capture (Alt N)" @click="open('Quick capture')"><Icon name="plus" /></button>
    <button class="tool" aria-label="Focus timer" title="Focus timer" @click="open('Focus')">
      <Icon name="timer" /><span v-if="end" class="tabular-nums hidden sm:inline">{{ clock }}</span>
    </button>
    <button class="tool relative" aria-label="Notifications" :title="'Notifications (' + props.count + ')'" @click="emit('notify')">
      <Icon name="bell" /><span v-if="count" :key="count" class="absolute top-0 right-0 bg-accent text-black rounded-full px-1 text-xs">{{ count }}</span>
    </button>
    <button class="tool hidden sm:flex" aria-label="Keyboard shortcuts" @click="open('Shortcuts')">?</button>
  </div>
  <dialog @close="showing = false" ref="dialog" class="planner space-y-4" :aria-label="mode" @cancel="busy && $event.preventDefault()">
    <template v-if="showing">
    <div class="flex justify-between items-center">
      <strong>{{ mode }}</strong>
      <button class="act" :disabled="busy" @click="dialog?.close()">Close</button>
    </div>
    <template v-if="mode === 'Search'">
      <input v-model="query" aria-label="Search workspace" placeholder="Search pages, actions and titles"
        @keydown.down.prevent="move(1)" @keydown.up.prevent="move(-1)" @keydown.enter.prevent="results[index]?.run()" />
      <div class="max-h-[50dvh] overflow-y-auto">
        <button v-for="(r,i) in results" :key="i" :id="'result-' + i"
          class="command-row flex gap-3 w-full p-2 justify-between text-left hover:bg-white/10"
          :class="{ 'text-accent': index === i }" @click="r.run()">
          {{ r.label }} <small class="capitalize">{{ r.group }}</small>
        </button>
        <p v-if="!results.length">No results</p>
      </div>
    </template>
    <form v-else-if="mode === 'Quick capture'" class="grid gap-3" @submit.prevent="save">
      <label>Save as<select v-model="idea"><option :value="false">Task</option><option :value="true">Idea in Memory</option></select></label>
      <label>Title<input required maxlength="200" v-model="title" :disabled="busy" /></label>
      <button class="act primary" :disabled="busy || !title.trim()">Save</button>
    </form>
    <div v-else-if="mode === 'Focus'" class="text-center grid gap-4">
      <label>Focus length<select v-model="minutes" :disabled="!!end || rest">
        <option v-for="n in [15,25,50]" :key="n" :value="n">{{ n }} minutes</option>
      </select></label>
      <p>{{ rest ? 'Break' : 'Focus' }} · Keep SYFU open</p>
      <strong class="text-5xl tabular-nums">{{ clock }}</strong>
      <button class="act primary" @click="end = end ? 0 : Date.now() + seconds * 1000">{{ end ? 'Pause' : 'Start' }}</button>
      <button class="act" @click="rest = false; reset()">Reset</button>
    </div>
    <div v-else><div v-for="[combo,label] in shortcuts" :key="combo" class="line"><kbd class="text-accent">{{ combo }}</kbd>{{ label }}</div></div>
    <p v-if="error" role="alert">{{ error }}</p>
    </template>
  </dialog>
</template>
<style scoped>
.tool {
  display: flex; align-items: center; justify-content: center; gap: 6px;
  border-radius: 8px; min-width: 34px; height: 36px; padding: 5px;
  cursor: pointer; font-size: 13px;
}
.tool:hover { background: var(--control); color: var(--color-accent) }
@media (width < 640px) { .tool.hidden { display: none } }
</style>
