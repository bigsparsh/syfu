<script lang="ts">
export interface GanttRow {
  id: string
  title: string
  detail: string
  desc: string
  /** Start minute of the day (0–1440). */
  start: number
  /** End minute of the day (0–1440). */
  end: number
  kind: 'workday' | 'slot'
}
</script>

<template>
  <div class="flex flex-col h-full min-h-0 bg-neutral-950">
    <!-- Body -->
    <div class="relative flex-1 min-h-0 overflow-auto" @mouseleave="hideTooltip">
      <div class="flex items-stretch">
        <!-- left gutter: labels -->
        <div class="sticky left-0 z-20 self-stretch w-[38%] max-w-[164px] shrink-0 bg-neutral-950 border-r border-white/15">
          <div class="h-7 border-b border-white/15"></div>
          <div
            v-for="row in rows"
            :key="row.id"
            class="flex flex-col justify-center pr-3 pl-4"
            :style="{ height: rowHeight + 'px' }"
          >
            <span class="flex items-center gap-1.5 min-w-0">
              <span
                class="w-1.5 h-1.5 inline-block shrink-0"
                :class="row.kind === 'workday' ? 'bg-white/40' : 'bg-white'"
              ></span>
              <span class="text-[11px] text-white truncate font-medium">{{ row.title }}</span>
            </span>
            <span class="pl-3 text-[9px] text-zinc-500 tabular-nums">{{ row.detail }}</span>
          </div>
        </div>

        <!-- right: ruler + lanes -->
        <div class="flex-1 min-w-0 px-4">
          <!-- ruler -->
          <div ref="ruler" class="sticky top-0 z-10 h-7 border-b border-white/15 bg-neutral-950">
            <div
              v-for="hour in hours"
              :key="hour"
              class="absolute top-0 h-full flex flex-col justify-center w-0"
              :style="{ left: hourLeft(hour) + 'px' }"
            >
              <span class="text-[9px] self-center text-zinc-500 tabular-nums">{{ formatHour(hour) }}</span>
            </div>
          </div>

          <!-- lanes -->
          <div class="relative">
            <div
              v-for="row in rows"
              :key="row.id"
              class="relative"
              :style="{ height: rowHeight + 'px' }"
            >
              <div
                v-for="hour in hours"
                :key="hour"
                class="absolute top-0 bottom-0 border-l border-white/[0.06]"
                :style="{ left: hourLeft(hour) + 'px' }"
              ></div>

              <div
                v-motion
                class="absolute top-1/2 -translate-y-1/2 flex items-center cursor-pointer overflow-hidden"
                :class="barClass(row)"
                :style="{
                  left: barLeftPx(row) + 'px',
                  width: barWidthPx(row) + 'px',
                  height: markerH + 'px',
                }"
                :initial="{ width: '0px' }"
                :animate="{ width: barWidthPx(row) + 'px' }"
                :transition="{ duration: 0.6, ease: [0.16, 1, 0.3, 1], delay: 0.1 }"
                @mouseenter="onHover(row, $event)"
                @mousemove="onMove($event)"
              >
                <span
                  v-if="barWidthPx(row) > 104"
                  class="px-2 text-[9px] font-semibold truncate"
                  :class="row.kind === 'workday' ? 'text-white/75' : 'text-black'"
                >
                  {{ row.title }}
                </span>
              </div>
            </div>

            <!-- now marker -->
            <div
              v-if="nowLeft !== null"
              class="absolute top-0 bottom-0 w-px bg-white z-10 pointer-events-none"
              :style="{ left: nowLeft + 'px' }"
            >
              <span class="absolute -top-0.5 -translate-x-1/2 text-[9px] bg-white text-black px-1">now</span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Legend -->
    <div class="flex flex-wrap items-center gap-2 px-2 py-2 border-t border-white/15 shrink-0">
      <div v-for="item in legend" :key="item.label" class="flex items-center gap-1.5">
        <span class="w-2.5 h-2.5 inline-block" :class="item.cls"></span>
        <span class="text-[9px] uppercase tracking-wider text-zinc-400">{{ item.label }}</span>
      </div>
      <span class="ml-auto text-[9px] uppercase tracking-wider text-zinc-500 tabular-nums">
        {{ rangeLabel }} · hover for details
      </span>
    </div>

    <!-- Tooltip -->
    <div
      v-if="hover.row"
      class="fixed z-50 w-64 pointer-events-none bg-white text-black border border-black p-3"
      :style="{ left: tipX() + 'px', top: tipY() + 'px' }"
    >
      <div class="flex items-start justify-between gap-2">
        <h3 class="text-[12px] font-bold leading-tight">{{ hover.row.title }}</h3>
        <span class="shrink-0 mt-0.5 px-1.5 py-0.5 text-[8px] font-bold uppercase tracking-widest bg-black text-white">
          {{ hover.row.kind === 'workday' ? 'Workday' : 'Slot' }}
        </span>
      </div>
      <p class="mt-1 text-[10px] tabular-nums text-zinc-700">{{ hover.row.detail }}</p>
      <p v-if="hover.row.desc" class="mt-1.5 text-[11px] leading-snug text-zinc-600">{{ hover.row.desc }}</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, onMounted, onUnmounted, ref } from 'vue'

const props = withDefaults(defineProps<{ rows: GanttRow[]; showNow?: boolean }>(), {
  showNow: true,
})

const rowHeight = 46
const markerH = 14
const ruler = ref<HTMLElement>()
const contentW = ref(0)
const observer = new ResizeObserver(([entry]) => {
  if (entry) contentW.value = entry.contentRect.width
})
onMounted(() => observer.observe(ruler.value!))
onUnmounted(() => observer.disconnect())

const timelineStart = computed(() =>
  props.rows.length
    ? Math.floor(Math.min(...props.rows.map((row) => row.start)) / 60) * 60
    : 8 * 60,
)

const timelineEnd = computed(() =>
  props.rows.length
    ? Math.ceil(Math.max(...props.rows.map((row) => row.end)) / 60) * 60
    : 18 * 60,
)

const spanMinutes = computed(() => Math.max(60, timelineEnd.value - timelineStart.value))
const pxPerMin = computed(() => contentW.value / spanMinutes.value)

const hours = computed(() => {
  const list: number[] = []
  const step = 60 * Math.ceil(spanMinutes.value / 60 / Math.max(1, Math.floor(contentW.value / 42)))
  for (let minute = timelineStart.value; minute < timelineEnd.value; minute += step) {
    list.push(minute)
  }
  if (timelineEnd.value - list[list.length - 1]! < step / 2 && list.length > 1) list.pop()
  list.push(timelineEnd.value)
  return list
})

const hourLeft = (minute: number) => (minute - timelineStart.value) * pxPerMin.value
const barLeftPx = (row: GanttRow) => (row.start - timelineStart.value) * pxPerMin.value
const barWidthPx = (row: GanttRow) =>
  Math.min(contentW.value - barLeftPx(row), Math.max(2, (row.end - row.start) * pxPerMin.value))

function formatHour(minute: number): string {
  const hour = Math.floor(minute / 60) % 24
  const h = hour % 12 === 0 ? 12 : hour % 12
  return h + (hour >= 12 ? 'p' : 'a')
}

function formatTime(minute: number): string {
  const hour = Math.floor(minute / 60) % 24
  const mins = minute % 60
  return `${String(hour).padStart(2, '0')}:${String(mins).padStart(2, '0')}`
}

const rangeLabel = computed(
  () => `${formatTime(timelineStart.value)} – ${formatTime(timelineEnd.value)}`,
)

function barClass(row: GanttRow): string {
  return row.kind === 'workday'
    ? 'bg-white/[0.08] border border-white/30'
    : 'bg-white'
}

const legend = [
  { label: 'Working day', cls: 'bg-white/10 border border-white/30' },
  { label: 'Time slot', cls: 'bg-white' },
]

// ---------------------------------------------------------------------------
// Tooltip
// ---------------------------------------------------------------------------
const hover = reactive<{ row: GanttRow | null; x: number; y: number }>({
  row: null,
  x: 0,
  y: 0,
})

function onHover(row: GanttRow, event: MouseEvent) {
  hover.row = row
  onMove(event)
}

function onMove(event: MouseEvent) {
  hover.x = event.clientX
  hover.y = event.clientY
}

function hideTooltip() {
  hover.row = null
}

function tipX(): number {
  return Math.min(hover.x + 16, (window?.innerWidth ?? 1024) - 276)
}

function tipY(): number {
  return Math.max(hover.y - 8 - 150, 8)
}

// ---------------------------------------------------------------------------
// Current-time marker
// ---------------------------------------------------------------------------
const nowLeft = computed<number | null>(() => {
  if (!props.showNow) return null
  const now = new Date()
  const minute = now.getHours() * 60 + now.getMinutes()
  if (minute < timelineStart.value || minute > timelineEnd.value) return null
  return (minute - timelineStart.value) * pxPerMin.value
})
</script>
