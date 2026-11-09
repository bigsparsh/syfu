<template>
  <div class="h-full w-full flex flex-col bg-neutral-950 border border-white/15 min-h-0">
    <!-- Toolbar -->
    <div class="h-12 flex items-center gap-3 px-3 border-b border-white/15 shrink-0">
      <Icon name="timetable" :size="15" class="text-white" />
      <h2 class="text-[11px] font-bold tracking-[0.22em] text-white uppercase sora">Timetable</h2>
      <span class="text-[10px] text-zinc-500 tabular-nums">{{ timetables.length }}</span>

      <div class="ml-auto flex items-center gap-2 shrink-0">
        <template v-if="timetables.length">
          <label class="hidden sm:inline text-[9px] uppercase tracking-wider text-zinc-500">view</label>
          <select
            v-model="selectedId"
            class="h-8 max-w-[15rem] sm:max-w-[22rem] px-2 bg-neutral-900 border border-white/20 text-white text-[10px] outline-none"
          >
            <option v-for="day in timetables" :key="day.id" :value="day.id">
              {{ timetableLabel(day) }}
            </option>
          </select>
        </template>
        <button
          class="w-8 h-8 flex items-center justify-center border border-white/15 text-white disabled:opacity-40"
          title="Refresh"
          :disabled="loading"
          @click="load"
        >
          <Icon name="refresh" :size="14" :class="loading ? 'animate-spin' : ''" />
        </button>
      </div>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="flex-1 flex flex-col items-center justify-center gap-3 text-zinc-500">
      <Icon name="timetable" :size="28" class="animate-pulse" />
      <p class="text-[11px] uppercase tracking-widest">Loading timetable…</p>
    </div>

    <!-- Error -->
    <div v-else-if="error" class="flex-1 flex flex-col items-center justify-center gap-3 px-6 text-center">
      <div class="px-3 py-2 border border-white/15 bg-neutral-900 text-[11px] text-zinc-300 max-w-lg">
        <span class="font-bold text-white uppercase tracking-wider text-[10px] mr-2">API unreachable</span>
        {{ error }} — start the backend and refresh.
      </div>
      <button class="px-3 h-8 text-[10px] font-bold uppercase tracking-wider bg-white text-black" @click="load">
        Retry
      </button>
    </div>

    <!-- Empty -->
    <div v-else-if="!hasContent" class="flex-1 flex flex-col items-center justify-center gap-3 px-6 text-center text-zinc-500">
      <Icon name="timetable" :size="30" />
      <p class="text-[13px] text-zinc-300">No timetable yet.</p>
      <p class="max-w-sm text-[11px] leading-relaxed text-zinc-500">
        Ask the assistant to create a timetable day or time slots, then refresh this view.
      </p>
    </div>

    <!-- Chart -->
    <template v-else>
      <div
        v-if="!timetables.length"
        class="px-4 py-2 border-b border-white/10 text-[10px] text-zinc-400 shrink-0"
      >
        No timetable days yet — showing the shared time slots.
      </div>
      <TimetableGantt :rows="rows" :show-now="showNow" class="flex-1 min-h-0" />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import Icon from '../../components/Icon.vue'
import {
  listTimeSlots,
  listTimetables,
  type TimeSlot,
  type TimetableDay,
} from '../../lib/timetableApi'
import TimetableGantt, { type GanttRow } from './TimetableGantt.vue'

const timetables = ref<TimetableDay[]>([])
const slots = ref<TimeSlot[]>([])
const selectedId = ref('')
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

const hasContent = computed(() => !!selectedTimetable.value || slots.value.length > 0)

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

  for (const slot of slots.value) {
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
    const [days, timeSlots] = await Promise.all([listTimetables(), listTimeSlots()])

    timetables.value = [...days].sort(
      (a, b) => new Date(b.dayStartTime).getTime() - new Date(a.dayStartTime).getTime(),
    )
    slots.value = [...timeSlots].sort(
      (a, b) => minutesFromTime(a.timeFrom) - minutesFromTime(b.timeFrom),
    )

    if (!timetables.value.some((day) => day.id === selectedId.value)) {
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

onMounted(load)
</script>
