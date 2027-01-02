<script setup lang="ts">
import { screenControls } from '../../lib/desktop'
import { useRoute } from 'vue-router'
import BehaviorView from './BehaviorView.vue'
import Accountability from './Accountability.vue'
const route = useRoute()
import { computed, ref } from 'vue'
import { automation, type Report } from '../../lib/automation'
import { today, useWorkspace } from '../../lib/workspace'
const day = ref(today()),
  report = ref<Report>(),
  error = ref('')
const minutes = computed(() => report.value?.days.reduce((sum, d) => sum + d.minutes, 0) ?? 0)
const remaining = computed(() => report.value?.due.filter((t) => !t.completed) ?? [])
const peak = computed(() => Math.max(1, ...(report.value?.days.map((d) => d.minutes) ?? [])))
const review = ref('')
const reviewing = ref(false)
async function generate() {
  const id = revision
  reviewing.value = true
  try {
    const result = await automation<{ review: string }>('week/review?day=' + day.value, 'POST')
    if (id === revision) review.value = result.review
  } catch (e) {
    if (id === revision) review.value = String(e)
  } finally {
    reviewing.value = false
  }
}
let revision = 0
async function load() {
  review.value = ''
  const id = ++revision
  try {
    const next = await automation<Report>('week?day=' + day.value)
    if (id === revision) {
      report.value = next
      error.value = ''
    }
  } catch (e) {
    error.value = String(e)
  }
}
useWorkspace(load)
function move(offset: number) {
  const dt = new Date(day.value + 'T12:00:00Z')
  dt.setUTCDate(dt.getUTCDate() + offset)
  day.value = offset ? dt.toISOString().slice(0, 10) : today()
  void load()
}
function download() {
  const r = report.value!
  const lines = [
    '# Weekly report · ' + r.days[0]!.day,
    '',
    minutes.value + ' scheduled minutes',
    ...r.days.map((d) => d.day + ' · ' + d.minutes + ' min · ' + d.completed + ' completed'),
    '',
    '## Completions by project',
    ...Object.entries(r.projects).map(([name, count]) => '- ' + name + ' · ' + count),
    '',
    '## Completed',
    ...r.finished.map((t) => '- ' + t),
    '',
    '## Still open and due this week',
    ...remaining.value.map((t) => '- ' + t.title),
  ]
  const url = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/markdown' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'syfu-week-' + r.days[0]!.day + '.md'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>
<template>
  <section class="planner page-grid">
    <nav v-if="screenControls" class="flex flex-wrap gap-2" aria-label="Analytics">
      <RouterLink class="act" :class="{primary:route.query.tab!=='accountability'&&route.query.tab!=='behavior'}" to="/dashboard/analytics">Weekly report</RouterLink>
      <RouterLink class="act" :class="{primary:route.query.tab==='accountability'}" to="/dashboard/analytics?tab=accountability">Accountability</RouterLink>
      <RouterLink class="act" :class="{primary:route.query.tab==='behavior'}" to="/dashboard/analytics?tab=behavior">Behavioral analytics</RouterLink>
    </nav>
    <BehaviorView v-if="screenControls && route.query.tab==='behavior'" />
    <Accountability v-else-if="screenControls && route.query.tab==='accountability'" />
    <template v-else>
    <div class="flex flex-wrap gap-2">
      <button class="act" @click="move(-7)">Previous week</button>
      <button class="act" @click="move(0)">This week</button>
      <button class="act" @click="move(7)">Next week</button>
      <button class="act primary ml-auto" v-if="report" @click="download">Download report</button>
    </div>
    <p role="alert" v-if="error">{{ error }}</p>
    <template v-else-if="report">
      <section class="panel review-card">
        <h2>Weekly review</h2>
        <p>Send dates, scheduled minutes, daily completion counts and the open due count to Gemini.</p>
        <button class="act mt-2" :disabled="reviewing" @click="generate">
          {{ reviewing ? 'Reviewing…' : 'Generate AI review' }}
        </button>
        <p role="status" class="whitespace-pre-wrap mt-2">{{ review }}</p>
      </section>
      <div class="panel report-card">
        <h2>Weekly report · {{ report.days[0]?.day }} — {{ report.days[6]?.day }}</h2>
        <div class="grid gap-3 sm:grid-cols-3 my-5">
          <div
            v-for="item in [
              { label: 'Completed this week', value: report.finished.length },
              { label: 'Scheduled minutes', value: minutes },
              { label: 'Still due', value: remaining.length },
            ]"
            :key="item.label"
          >
            <strong class="text-3xl sora">{{ item.value }}</strong>
            <p>{{ item.label }}</p>
          </div>
        </div>
        <div class="mb-5" v-if="report.finished.length">
          <h2>Completions by project</h2>
          <span class="mr-4" v-for="(count, project) in report.projects" :key="project"
            >{{ project }} · {{ count }}</span
          >
        </div>
        <h2>Booked time by day</h2>
        <div
          v-for="d in report.days"
          :key="d.day"
          class="grid grid-cols-[3rem_1fr_4rem_5rem] gap-2 items-center mt-3 tabular-nums"
        >
          <span>{{
            new Date(d.day + 'T12:00').toLocaleDateString(undefined, { weekday: 'short' })
          }}</span>
          <progress class="progress-track" :value="d.minutes" :max="peak"
            :aria-label="'Booked minutes on ' + d.day" />
          <span>{{ d.minutes }} min</span><span>{{ d.completed }} done</span>
        </div>
        <p class="text-xs mt-5">
          Scheduled minutes sum all dated slots, including overlaps. Completions count tasks with a
          recorded finish date.
        </p>
      </div>
      <div class="grid sm:grid-cols-2 gap-3">
        <div class="panel">
          <h2>Completed</h2>
          <p v-if="!report.finished.length">No recorded completions.</p>
          <div v-for="(title, i) in report.finished" :key="i" class="line">{{ title }}</div>
        </div>
        <div class="panel">
          <h2>Open deadlines</h2>
          <p v-if="!remaining.length">No outstanding deadlines this week.</p>
          <RouterLink v-for="(t, i) in remaining" :key="i" class="line" to="/dashboard/tasks"
            >{{ t.title }} →</RouterLink
          >
        </div>
      </div>
    </template>
    </template>
  </section>
</template>
