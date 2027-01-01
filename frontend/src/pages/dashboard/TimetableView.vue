<template>
  <section class="planner page-grid" data-item-group>
    <div v-glide="quarters" class="segmented glide">
      <button class="act" :aria-pressed="!quarters" :class="{primary: !quarters}" @click="quarters=false">Timeline</button>
      <button class="act" :aria-pressed="quarters" :class="{primary: quarters}" @click="quarters=true">Quarters</button>
    </div>
    <QuarterView :tasks="tasks" :compact="!quarters" :day="selectedTimetable?.dayStartTime.slice(0,10) || quarterDay"
      @date="chooseDate" @open="quarters=true" />
    <template v-if="!quarters">
    <div class="day-toolbar" v-actions :data-action-id="selectedTimetable && 'workday-' + selectedTimetable.id">
      <select aria-label="View day" v-model="selectedId">
        <option value="">Unassigned slots</option>
        <option v-for="day in timetables" :key="day.id" :value="day.id">
          {{ timetableLabel(day) }}
        </option>
      </select>
      <ItemMenu v-for="day in [null, ...(selectedTimetable ? [selectedTimetable] : [])]"
        :key="day?.id || 'new'" label="Day" :inline="!day">
        <ActionForm
          :label="day ? 'Edit day' : 'New day'"
          @open="startDay(day)"
          :action="() => saveDay(day)"
          @saved="load"
        >
          <label>Date<input type="date" required v-model="date" /></label>
          <label>Start<input type="time" required v-model="start" /></label>
          <label>End<input type="time" required v-model="end" /></label>
        </ActionForm>
        <ActionForm
          v-if="day"
          label="Delete day"
          remove
          :action="() => deleteTimetables([selectedId])"
          @saved="load"
          >Delete {{ timetableLabel(day) }} and all {{ visible.length }} slots?</ActionForm
        >
      </ItemMenu>
      <button class="act" @click="load">Refresh</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="loading">Loading…</p>
    <TimetableGantt v-if="rows.length" :rows="rows" :show-now="showNow" />
    <div class="panel slots-panel">
      <div v-actions :data-action-id="slot?.id" v-for="slot in [undefined, ...visible]" :class="{ 'found-item': slot?.id && slot?.id === $route.query.id }" :key="slot?.id || 'new'" class="line">
        <div class="grow min-w-0 break-words">
          <h2>
            {{
              slot
                ? slot.timeFrom.slice(0, 5) + ' – ' + slot.timeTo.slice(0, 5)
                : 'Time slots · ' + visible.length
            }}
          </h2>
          <strong>{{ slot?.title }}</strong>
          <p>{{ slot?.description }}</p>
          <p v-if="slot">
            {{
              tasks
                .filter((t) => slot.task_ids.includes(t.id))
                .map((t) => t.title)
                .join(', ')
            }}
          </p>
        </div>
        <ItemMenu label="Slot" :inline="!slot">
          <ActionForm
            :label="slot ? 'Edit slot' : 'New slot'"
            @open="startSlot(slot)"
            :action="() => saveSlot(slot)"
            @saved="load"
          >
            <label>Title<input required maxlength="40" v-model.trim="draft.title" /></label>
            <label>Description<textarea maxlength="250" v-model="draft.description" /></label>
            <label
              >Day<select v-model="draft.table_id">
                <option :value="null">Unassigned</option>
                <option v-for="day in timetables" :key="day.id" :value="day.id">
                  {{ timetableLabel(day) }}
                </option>
              </select></label
            >
            <p>Assigned slots notify you at the start and end. Manage alerts in Jobs.</p>
            <label>From<input type="time" required v-model="draft.timeFrom" /></label>
            <label>To<input type="time" required v-model="draft.timeTo" /></label>
            <div class="max-h-36 overflow-auto">
              <h2>Linked tasks</h2>
              <label v-for="task in tasks" :key="task.id"
                ><input type="checkbox" :value="task.id" v-model="draft.task_ids" />
                {{ task.title }}</label
              >
            </div>
          </ActionForm>
          <ActionForm
            v-if="slot"
            label="Delete slot"
            remove
            :action="() => deleteTimeSlots([slot!.id])"
            @saved="load"
            >Delete {{ slot.title }}?</ActionForm
          >
        </ItemMenu>
      </div>
    </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { useRoute } from 'vue-router'
import { refreshJobs } from '../../lib/jobs'
import { useWorkspace } from '../../lib/workspace'
import ActionForm from './ActionForm.vue'
import QuarterView from './QuarterView.vue'

import { computed, ref } from 'vue'
import { preferences, today } from '../../lib/workspace'
import { listTasks, type Task } from '../../lib/tasksApi'
import {
  createTimetables,
  updateTimetables,
  deleteTimetables,
  createTimeSlots,
  updateTimeSlots,
  deleteTimeSlots,
  type TimeSlotDraft,
} from '../../lib/timetableApi'
import { listTimeSlots, listTimetables, type TimeSlot, type TimetableDay } from '../../lib/timetableApi'
import TimetableGantt, { type GanttRow } from './TimetableGantt.vue'

const timetables = ref<TimetableDay[]>([])
const slots = ref<TimeSlot[]>([])
const selectedId = ref(String(useRoute().query.table ?? 'initial'))
const quarters = ref(false)
const quarterDay = ref(today())
function chooseDate(value: string) {
  quarterDay.value = value
  selectedId.value = timetables.value.find(t => t.dayStartTime.startsWith(value))?.id || ''
}
const loading = ref(true)
const error = ref<string | null>(null)

const selectedTimetable = computed(
  () => timetables.value.find((day) => day.id === selectedId.value) ?? null,
)

function minutesFromIso(value: string): number {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 0
  return date.getHours() * 60 + date.getMinutes()
}

function minutesFromTime(value: string): number {
  const [hours = '0', minutes = '0'] = value.split(':')
  return Number(hours) * 60 + Number(minutes)
}

function formatTime(minute: number): string {
  const hour = Math.floor(minute / 60) % 24
  const mins = minute % 60
  return `${String(hour).padStart(2, '0')}:${String(mins).padStart(2, '0')}`
}

function formatDay(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Unknown day'
  return date.toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  })
}

function timeFromIso(value: string): string {
  return formatTime(minutesFromIso(value))
}

function timetableLabel(day: TimetableDay): string {
  return `${formatDay(day.dayStartTime)} · ${timeFromIso(day.dayStartTime)} – ${timeFromIso(day.dayEndTime)}`
}

const visible = computed(() => slots.value.filter((slot) => (slot.table_id ?? '') === selectedId.value))
const tasks = ref<Task[]>([])
const date = ref(''),
  start = ref(''),
  end = ref('')
const draft = ref<TimeSlotDraft>({ title: '', timeFrom: '', timeTo: '', task_ids: [] })
function startDay(day: TimetableDay | null) {
  date.value = day?.dayStartTime.slice(0, 10) ?? today()
  start.value = day?.dayStartTime.slice(11, 16) ?? preferences.start
  end.value = day?.dayEndTime.slice(11, 16) ?? preferences.end
}
async function saveDay(day: TimetableDay | null) {
  if (start.value >= end.value) throw Error('End must be later than start.')
  const data = { dayStartTime: date.value + 'T' + start.value, dayEndTime: date.value + 'T' + end.value }
  if (day) await updateTimetables([{ id: day.id, ...data }])
  else selectedId.value = (await createTimetables([data]))[0]!.id
}
function startSlot(slot?: TimeSlot) {
  draft.value = {
    title: slot?.title ?? '',
    description: slot?.description ?? '',
    table_id: selectedTimetable.value?.id ?? null,
    timeFrom:
      slot?.timeFrom.slice(0, 5) ??
      selectedTimetable.value?.dayStartTime.slice(11, 16) ??
      preferences.start,
    timeTo: slot?.timeTo.slice(0, 5) ?? '',
    task_ids: [...(slot?.task_ids ?? [])],
  }
}
async function saveSlot(slot?: TimeSlot) {
  const data = draft.value
  if (data.timeFrom >= data.timeTo) throw Error('Choose a later end time.')
  if (slot) await updateTimeSlots([{ id: slot.id, ...data }])
  else await createTimeSlots([data])
  selectedId.value = data.table_id ?? ''
}

const rows = computed<GanttRow[]>(() => {
  const result: GanttRow[] = []
  const day = selectedTimetable.value

  if (day) {
    const start = minutesFromIso(day.dayStartTime)
    const end = minutesFromIso(day.dayEndTime)
    result.push({
      id: `workday-${day.id}`,
      title: 'Working day',
      detail: `${formatTime(start)} – ${formatTime(end)}`,
      desc: `Scheduled working day for ${formatDay(day.dayStartTime)}.`,
      start,
      end: Math.max(end, start + 1),
      kind: 'workday',
    })
  }

  for (const slot of visible.value) {
    const start = minutesFromTime(slot.timeFrom)
    const end = minutesFromTime(slot.timeTo)
    result.push({
      id: slot.id,
      title: slot.title,
      detail: `${formatTime(start)} – ${formatTime(end)}`,
      desc: slot.description ?? '',
      start,
      end: Math.max(end, start + 1),
      kind: 'slot',
    })
  }

  return result.sort((a, b) => {
    if (a.kind !== b.kind) return a.kind === 'workday' ? -1 : 1
    return a.start - b.start
  })
})

const showNow = computed(() => {
  const day = selectedTimetable.value
  if (!day) return true
  const start = new Date(day.dayStartTime)
  if (Number.isNaN(start.getTime())) return false
  return start.toDateString() === new Date().toDateString()
})

async function load() {
  loading.value = true
  error.value = null
  try {
    const [days, timeSlots, items] = await Promise.all([listTimetables(), listTimeSlots(), listTasks()])
    tasks.value = items

    timetables.value = [...days].sort(
      (a, b) => new Date(b.dayStartTime).getTime() - new Date(a.dayStartTime).getTime(),
    )
    void refreshJobs()
    slots.value = [...timeSlots].sort(
      (a, b) => minutesFromTime(a.timeFrom) - minutesFromTime(b.timeFrom),
    )

    if (selectedId.value && !timetables.value.some((day) => day.id === selectedId.value)) {
      selectedId.value = timetables.value[0]?.id ?? ''
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
    timetables.value = []
    slots.value = []
  } finally {
    loading.value = false
  }
}

import { nextTick as afterRender } from 'vue'
useWorkspace(async () => {
  await load()
  await afterRender()
  document.querySelector('.found-item, [data-found]')?.scrollIntoView({ block: 'center' })
})
</script>

<style scoped>
.day-toolbar {
  display: grid;
  grid-template-columns: minmax(180px, 330px);
  grid-auto-columns: max-content;
  grid-auto-flow: column;
  align-items: center;
  gap: 8px;
}
.planner .day-toolbar select { width: 100%; margin: 0 }
.slots-panel > .line:first-child { border: 0; padding: 0 }
.slots-panel h2 { margin: 0 }
@media (max-width: 780px) {
  .day-toolbar { grid-template-columns: repeat(2, minmax(0,1fr)); grid-auto-flow: row }
  .day-toolbar select { grid-column: 1/-1 }
}
</style>
