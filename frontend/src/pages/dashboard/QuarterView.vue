<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  quarterApi,
  quarterNow,
  templateKey,
  type Board,
  type Move,
  type Settings,
  type Tick,
} from '../../lib/quarters'
import { setTaskCompleted, type Task } from '../../lib/tasksApi'
import { invalidate, today, useWorkspace } from '../../lib/workspace'

const props = defineProps<{ tasks: Task[]; day: string; compact: boolean }>()
const emit = defineEmits<{ date: [day: string]; open: [] }>()
const board = ref<Board>()
const draft = ref<Settings>()
const goals = ref<string[]>([])
const busy = ref(false)
const error = ref('')
const editing = ref(false)
const dirty = ref(false)
const tab = ref<'weekday' | 'weekend'>('weekday')
const taskId = ref('')
const target = ref(0)
const estimate = ref<number | ''>('')
const preview = ref<{ moves: (Move & { title: string })[]; skipped: string[] }>()
const templates = computed(() => board.value?.settings[templateKey(props.day)] ?? [])
const available = computed(() =>
  props.tasks.filter(
    (t) => !t.completed && !board.value?.assigned[t.id] && !board.value?.fixedIds.includes(t.id),
  ),
)
let revision = 0
async function load() {
  if (!props.day) return
  const id = ++revision
  try {
    const data = await quarterApi<Board>('?day=' + props.day)
    if (id !== revision) return
    board.value = data
    if (!dirty.value) goals.value = [...data.goals]
    if (!editing.value) draft.value = structuredClone(data.settings)
  } catch (e) {
    error.value = String(e)
  }
}
useWorkspace(load)
watch(
  () => props.day,
  () => {
    dirty.value = false
    preview.value = undefined
    board.value = undefined
    void load()
  },
)
watch(quarterNow, () => {
  if (!busy.value && !editing.value) void load()
})
async function run(action: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
    preview.value = undefined
    taskId.value = ''
    estimate.value = ''
    quarterNow.value = await quarterApi<Tick>('/tick', 'POST')
    await load()
    invalidate()
  } catch (e) {
    error.value = String(e)
  } finally {
    busy.value = false
  }
}
function move(moves: Move[], planned = false) {
  return run(() => quarterApi('/tasks?day=' + props.day + '&planned=' + planned, 'PUT', moves))
}
function drop(event: DragEvent, q: number) {
  const id = event.dataTransfer?.getData('text/plain')
  const item = board.value?.blocks.flatMap((b) => b.items).find((t) => t.id === id)
  if (item) void move([{ id: item.id, estimate: item.estimate, q }])
}
async function plan(ai: boolean) {
  busy.value = true
  error.value = ''
  preview.value = undefined
  try {
    preview.value = await quarterApi('/plan?day=' + props.day + '&ai=' + ai, 'POST')
  } catch (e) {
    error.value = String(e)
  } finally {
    busy.value = false
  }
}
function saveSettings() {
  return run(async () => {
    await quarterApi('/settings', 'PUT', draft.value)
    editing.value = false
  })
}
function saveGoals() {
  return run(async () => {
    await quarterApi('/goals?day=' + props.day, 'PUT', { goals: goals.value })
    dirty.value = false
  })
}
</script>

<template>
  <p v-if="error" role="alert" class="text-amber-300">{{ error }}</p>
  <template v-if="board && compact">
    <div class="panel grid gap-2" v-if="board.enabled || board.blocks.some((b) => b.items.length)">
      <div class="flex items-center justify-between">
        <h2>Flexible tasks · {{ day }}</h2>
        <button class="act" @click="emit('open')">Open quarters</button>
      </div>
      <div v-for="(b, i) in board.blocks" :key="i" class="flex flex-wrap gap-2">
        <span class="text-sky-300">Q{{ i + 1 }} · {{ templates[i]?.name }}</span>
        {{ b.items.map((t) => (t.done ? '✓ ' : '') + t.title).join(' · ') || '—' }}
      </div>
    </div>
  </template>
  <fieldset v-else-if="board && draft" :disabled="busy" class="grid gap-3 min-w-0">
    <div class="flex flex-wrap items-end gap-2">
      <label
        >Quarter date<input
          type="date"
          :value="day"
          @change="
            ($event.target as HTMLInputElement).value &&
            emit('date', ($event.target as HTMLInputElement).value)
          "
      /></label>
      <button class="act" @click="emit('date', today())">Today</button>
      <button
        class="act"
        @click="editing = !editing; tab = templateKey(day)"
      >
        Quarter settings
      </button>
      <button class="act ml-auto" :disabled="dirty" @click="plan(false)">Plan locally</button>
      <button class="act primary" :disabled="dirty" @click="plan(true)">AI plan</button>
    </div>
    <p>
      Fixed appointments stay on the Timeline. AI planning sends open task titles, priorities,
      deadlines and daily goals to Gemini. Review either plan before applying.
    </p>
    <form class="panel grid gap-3" v-if="editing" @submit.prevent="saveSettings">
      <div class="flex gap-2">
        <button
          type="button"
          class="act"
          :class="{ primary: tab === 'weekday' }"
          @click="tab = 'weekday'"
        >
          Weekdays
        </button>
        <button
          type="button"
          class="act"
          :class="{ primary: tab === 'weekend' }"
          @click="tab = 'weekend'"
        >
          Weekends
        </button>
      </div>
      <div
        class="quarter-hours"
        v-for="(b, i) in draft[tab]"
        :key="tab + i"
      >
        <label class="col-span-2"
          >Q{{ i + 1 }} name<input required maxlength="40" v-model="b.name"
        /></label>
        <label>Start<input type="time" required v-model="b.start" /></label>
        <label>End<input type="time" required v-model="b.end" /></label>
      </div>
      <label
        ><input type="checkbox" v-model="draft.rollover" /> Carry unfinished tasks into the next
        quarter, including tomorrow</label
      >
      <label
        ><input type="checkbox" v-model="draft.balance" /> Automatically rebalance today's flexible
        tasks by deadline and priority</label
      >
      <label
        ><input type="checkbox" v-model="draft.notify" /> Show quarter transitions while SYFU is
        open</label
      >
      <p>Keep quarters in order without overlaps. Template changes apply to every matching day.</p>
      <button class="act primary justify-self-start">Save quarter settings</button>
    </form>
    <div class="panel grid gap-2" v-if="preview">
      <h2>Proposed schedule</h2>
      <div v-for="item in preview.moves" :key="item.id">
        Q{{ Number(item.q) + 1 }} · {{ item.title }}
      </div>
      <p v-if="!preview.moves.length">No tasks fit the available time.</p>
      <p v-if="preview.skipped.length">Unchanged · {{ preview.skipped.join(', ') }}</p>
      <div class="flex gap-2">
        <button class="act primary" v-if="preview.moves.length" @click="move(preview.moves, true)">
          Apply plan
        </button>
        <button class="act" @click="preview = undefined">Cancel plan</button>
      </div>
    </div>
    <form
      class="panel assignment-fields"
      @submit.prevent="move([{ id: taskId, q: target, estimate: estimate || null }])"
    >
      <label class="grow min-w-0"
        >Open task
        <select aria-label="Open task" required v-model="taskId" class="max-w-full">
          <option value="">Choose a task</option>
          <option v-for="t in available" :key="t.id" :value="t.id">{{ t.title }}</option>
        </select>
      </label>
      <label
        >Quarter<select v-model="target">
          <option v-for="(_, i) in templates" :key="i" :value="i">Q{{ i + 1 }}</option>
        </select></label
      >
      <label class="min-w-0"
        >Minutes<input
          type="number"
          min="1"
          max="1440"
          placeholder="Task default"
          v-model.number="estimate"
      /></label>
      <button class="act primary">Assign task</button>
      <RouterLink class="underline p-2" to="/dashboard/tasks">Manage tasks</RouterLink>
    </form>
    <p v-if="!board.enabled">
      Your first assignment enables automatic rollover and in-app transition alerts. Adjust either
      in Quarter settings.
    </p>
    <div class="grid gap-3 md:grid-cols-2 2xl:grid-cols-4">
      <section
        v-for="(block, i) in board.blocks"
        :key="i"
        class="panel min-w-0 grid content-start gap-3"
        :class="{ 'ring-1 ring-sky-400': i === board.active }"
        @dragover.prevent
        @drop.prevent="drop($event, i)"
      >
        <div class="flex justify-between gap-2">
          <strong>Q{{ i + 1 }} · {{ templates[i]?.name }}</strong>
          <span class="text-sky-300" v-if="i === board.active">Now</span>
        </div>
        <span class="text-xs text-zinc-400"
          >{{ templates[i]?.start.slice(0, 5) }} – {{ templates[i]?.end.slice(0, 5) }}</span
        >
        <label
          >Q{{ i + 1 }} goal<input
            maxlength="200"
            v-model="goals[i]"
            @input="dirty = true"
            placeholder="Set an objective"
        /></label>
        <span :class="block.remaining < 0 ? 'text-amber-300' : 'text-zinc-300'"
          >{{ Math.abs(block.remaining) }} min
          {{ block.remaining < 0 ? 'over capacity' : 'free' }} ·
          {{
            block.items.length
              ? Math.round((block.items.filter((t) => t.done).length * 100) / block.items.length)
              : 0
          }}% done</span
        >
        <progress
          class="progress-track"
          :aria-label="'Q' + (i + 1) + ' completion'"
          :max="block.items.length || 1"
          :value="block.items.filter((t) => t.done).length"
        />
        <div
          v-for="slot in block.fixed"
          :key="slot.id"
          class="border-l-2 border-zinc-600 pl-2 text-zinc-400"
        >
          {{ slot.start.slice(0, 5) }}–{{ slot.end.slice(0, 5) }} · {{ slot.title }}
        </div>
        <div v-for="t in block.items" :key="t.id" class="grid gap-2 bg-white/5 rounded-xl p-3">
          <div
            class="cursor-grab select-none text-xs text-sky-300"
            draggable="true"
            :aria-label="'Drag ' + t.title"
            @dragstart="$event.dataTransfer?.setData('text/plain', t.id)"
          >
            ⠿ Drag to move
          </div>
          <label
            ><input
              type="checkbox"
              :checked="t.done"
              @change="run(() => setTaskCompleted(t.id, !t.done))"
            />
            {{ t.title }} · {{ t.minutes }}m</label
          >
          <select
            :aria-label="'Move ' + t.title"
            :value="i"
            @change="
              move([
                {
                  id: t.id,
                  estimate: t.estimate,
                  q:
                    ($event.target as HTMLSelectElement).value === ''
                      ? null
                      : Number(($event.target as HTMLSelectElement).value),
                },
              ])
            "
          >
            <option v-for="(_, j) in templates" :key="j" :value="j">Q{{ j + 1 }}</option>
            <option value="">Unassign</option>
          </select>
        </div>
      </section>
    </div>
    <button class="act justify-self-start" :disabled="!dirty" @click="saveGoals">
      Save daily goals
    </button>
    <div class="panel grid gap-2">
      <h2>Tasks completed by time of day · Last 28 days</h2>
      <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div v-for="(count, i) in board.counts" :key="i">
          Q{{ i + 1 }} · {{ count }}
          <progress
            class="progress-track mt-2"
            :aria-label="'Q' + (i + 1) + ' tasks completed in the last 28 days'"
            :max="Math.max(1, ...board.counts)"
            :value="count"
          />
        </div>
      </div>
      <p>Uses completion times and your current weekday and weekend templates.</p>
    </div>
  </fieldset>
</template>
