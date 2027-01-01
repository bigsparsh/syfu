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
  <section class="timeline" :style="{ '--inset-track': inset + 'px' }" aria-label="Schedule timeline">
    <div class="axis-name">Schedule</div>
    <div class="track axis" ref="ruler">
      <time v-for="hour in hours" :key="hour" :style="{ left: tickPosition(hour) }">{{ formatTime(hour) }}</time>
    </div>
    <template v-for="row in rows" :key="row.id">
      <div v-actions="row.id" class="lane-label" :title="row.title">
        <strong class="truncate">{{ row.title }}</strong>
        <small>{{ row.detail }}</small>
      </div>
      <div class="track lane" v-actions="row.id">
        <i v-for="hour in hours" :key="hour" :style="{ left: position(hour) }"></i>
        <button class="interval" :class="row.kind" :aria-label="row.title + ' ' + row.detail"
          :aria-expanded="expanded === row.id" :title="[row.title,row.detail,row.desc].filter(Boolean).join(' · ')"
          :style="{ left: position(row.start), width: positionWidth(row) }"
          @click="expanded = expanded === row.id ? null : row.id">
        </button>
        <i v-if="current !== null" class="now" :style="{ left: position(current) }"></i>
      </div>
      <div v-actions="row.id" v-if="expanded === row.id" class="lane-details">
        <strong>{{ row.title }}</strong> · {{ row.detail }}
        <p v-if="row.desc">{{ row.desc }}</p>
      </div>
    </template>
    <footer>
      <span v-if="rows.some(r => r.kind === 'workday')"><b class="workday"></b>Working day</span>
      <span v-if="rows.some(r => r.kind === 'slot')"><b class="slot"></b>Time slot</span>
      <span v-if="current !== null" class="ml-auto">Now {{ formatTime(current) }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { vActions } from './itemActions'
import { computed, onMounted, onUnmounted, ref } from 'vue'
const props = withDefaults(defineProps<{ rows: GanttRow[]; showNow?: boolean }>(), { showNow: true })
const expanded = ref<string | null>(null)
const ruler = ref<HTMLElement>()
const inset = 28
const contentW = ref(0)
const observer = new ResizeObserver(([entry]) => {
  if (entry) contentW.value = Math.max(0, entry.contentRect.width - inset * 2)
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
const hours = computed(() => {
  const span = spanMinutes.value / 60
  const maxTicks = Math.max(1, Math.floor(contentW.value / 63))
  const step = Math.ceil(span / maxTicks)
  const list = [timelineStart.value]
  for (let h = step; h <= span - Math.ceil(span / maxTicks); h += step) {
    list.push(timelineStart.value + h * 60)
  }
  list.push(timelineEnd.value)
  return list
})
const tickPosition = (minute: number) =>
  inset + (minute - timelineStart.value) * contentW.value / spanMinutes.value + 'px'
const position = (minute: number) => 100 * (minute - timelineStart.value) / spanMinutes.value + '%'
const positionWidth = (row: GanttRow) => 100 * (row.end - row.start) / spanMinutes.value + '%'

function formatTime(minute: number): string {
  const hour = Math.floor(minute / 60) % 24
  const mins = minute % 60
  return `${String(hour).padStart(2, '0')}:${String(mins).padStart(2, '0')}`
}

const now = ref(new Date())
const timer = setInterval(() => { now.value = new Date() }, 30000)
onUnmounted(() => clearInterval(timer))
const current = computed(() => {
  const minute = now.value.getHours() * 60 + now.value.getMinutes()
  return props.showNow && minute >= timelineStart.value && minute <= timelineEnd.value ? minute : null
})
</script>

<style scoped>
.timeline {
  display: grid;
  grid-template-columns: clamp(105px, 22%, 220px) minmax(0, 1fr);
  align-content: start;
  background: var(--surface);
  border: 1px solid var(--divider);
  border-radius: var(--radius-panel);
  overflow-y: auto;
  max-height: min(55dvh, 540px);
}
.axis-name, .lane-label {
  padding: 12px clamp(8px, 1.2vw, 20px);
  border-right: 1px solid var(--divider);
}
.axis-name, .axis {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--surface);
  color: var(--color-zinc-400);
  font-size: 12px;
}
.track { min-width: 0 }
.lane { margin-inline: var(--inset-track) }
.axis time, .lane-label small, footer {
  font: 12px/1.5 var(--mono);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow-wrap: normal;
}
.axis time {
  position: absolute;
  top: 50%;
  transform: translate(-50%, -50%);
}
.lane-label { display: grid; gap: 3px; font-size: 14px }
.lane-label small { color: var(--color-zinc-400) }
.lane, .lane-label, footer { border-top: 1px solid var(--divider) }
.lane { position: relative; min-height: 52px }
.lane i { position: absolute; inset-block: 0; width: 1px; background: var(--divider); pointer-events: none }
.lane .now { background: var(--color-accent); width: 2px }
.interval {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  min-width: 3px;
  height: 26px;
  border-radius: 6px;
  cursor: pointer;
}
.interval:is(:hover,[aria-expanded=true]) { outline: 2px solid var(--color-accent); outline-offset: 2px }
.workday {
  border: 1px solid var(--stroke);
  background: repeating-linear-gradient(-45deg, var(--control) 0 4px, var(--divider) 4px 5px);
}
.slot { background: var(--color-accent) }
footer, .lane-details { grid-column: 1 / -1; padding: 12px 16px }
.lane-details { background: var(--control) }
footer { display: flex; gap: 12px; flex-wrap: wrap; color: var(--color-zinc-400) }
footer span { display: inline-flex; align-items: center; gap: 6px }
footer b { width: 10px; height: 10px; border-radius: 3px }
@media(max-width: 600px) {
  .lane-label small, .axis time, footer { font-size: 11px }
  .lane-label { font-size: 13px }
}
</style>
