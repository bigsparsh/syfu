<script setup lang="ts">
import ScreenJobs from './ScreenJobs.vue'
import { screenControls } from '../../lib/desktop'
import MemoryJobs from './MemoryJobs.vue'
import { computed, ref, onMounted } from 'vue'
import { alerts, changeJob, desktopAlerts, due, formatTime, localTime, permission,
  problem, refreshJobs, toggleDesktop, upcoming, type Alert } from '../../lib/jobs'

const tabs = ['Upcoming', 'Due now', 'Dismissed'] as const
const tab = ref<typeof tabs[number]>('Upcoming')
const maintenance = ref<HTMLElement>()
const filter = ref('')
const title = ref('')
const at = ref(localTime(new Date(Date.now() + 3600000)).slice(0,16))
const repeat = ref('once')
const busy = ref(false)
const message = ref('')
const groups = computed(() => ({
  Upcoming: upcoming.value,
  'Due now': due.value,
  Dismissed: alerts.value.filter(a => a.status === 'dismissed').reverse(),
}))
const rows = computed(() => groups.value[tab.value].filter(a =>
  (a.title + ' ' + a.kind).toLowerCase().includes(filter.value.trim().toLowerCase())))
async function add() {
  if (busy.value) return
  busy.value = true
  message.value = ''
  if (await changeJob('', 'POST', { title: title.value, at: at.value, repeat: repeat.value })) {
    title.value = ''
    filter.value = ''
    tab.value = 'Upcoming'
    message.value = 'Reminder scheduled for ' + formatTime(at.value)
  }
  busy.value = false
}
async function cancel(item: Alert) {
  if (item.job && confirm('Delete this reminder and any future repeats?')) {
    await changeJob('/' + item.job, 'DELETE')
    message.value = ''
  }
}
onMounted(refreshJobs)
</script>
<template>
  <div class="planner page-grid jobs">
    <ScreenJobs v-if="screenControls" />
    <section class="panel grid grid-cols-1 gap-3">
      <div class="flex flex-wrap gap-3 items-center justify-between">
        <h2 class="grow">New reminder</h2>
        <button class="act" @click="maintenance?.scrollIntoView({ block: 'start' })">Memory schedules ↓</button>
        <button class="act" :disabled="permission === 'unsupported' || permission === 'denied'"
          @click="toggleDesktop">{{ desktopAlerts ? 'Turn off desktop alerts' : 'Enable desktop alerts' }}</button>
      </div>
      <p v-if="permission === 'denied'">Allow notifications in site settings to enable desktop alerts.</p>
      <p v-if="permission === 'unsupported'">Desktop notifications are unavailable in this browser.</p>
      <form class="fields" @submit.prevent="add">
        <label>Title<input v-model.trim="title" required maxlength="120" placeholder="What should I remind you about?" /></label>
        <label>Date and time<input type="datetime-local" v-model="at" required /></label>
        <label>Repeat<select v-model="repeat" aria-label="Repeat">
          <option value="once">Once</option><option value="daily">Daily</option>
          <option value="weekdays">Weekdays</option><option value="weekly">Weekly</option>
        </select></label>
        <button class="act primary" :disabled="busy || !title">Add reminder</button>
      </form>
      <p class="text-xs text-zinc-400">Local time · Keep SYFU open for live alerts. One-time reminders and recent missed alerts appear when you return.</p>
      <p v-if="problem" role="alert">{{ problem }}</p>
      <p v-else-if="message" role="status">{{ message }}</p>
    </section>
    <section class="panel grid grid-cols-1 gap-4">
      <div class="flex flex-wrap gap-3 items-center justify-between">
        <div class="flex flex-wrap gap-2">
          <button v-for="t in tabs" :key="t" class="act" :aria-pressed="tab === t"
            :class="{primary: tab === t}" @click="tab=t">{{ t }} ({{ groups[t].length }})</button>
        </div>
        <input v-model="filter" class="max-w-xs" type="search" aria-label="Filter alerts" placeholder="Filter alerts" />
      </div>
      <button v-if="due.length && tab !== 'Due now'" class="act justify-self-start"
        @click="tab='Due now'; filter=''">Due now · {{ due[0]?.title }}{{ due.length > 1 ? ' and ' + (due.length - 1) + ' more' : '' }}</button>
      <p class="text-xs text-zinc-400">Timed tasks, working days, slots, focus timers and synced calendar events are added automatically. Quarter alerts show the next seven days.</p>
      <p v-if="!rows.length" class="text-zinc-400 py-6 text-center">{{ filter ? 'No matching alerts.' : 'No alerts here.' }}</p>
      <div v-for="item in rows" :key="item.id" class="line gap-3 flex-wrap">
        <time class="tabular-nums text-sm text-accent" :datetime="item.at">{{ formatTime(item.at) }}</time>
        <div class="grow min-w-0 break-words">
          <RouterLink v-if="item.route" :to="item.route" class="font-medium hover:underline">{{ item.title }}</RouterLink>
          <strong v-else>{{ item.title }}</strong>
          <div class="text-xs text-zinc-400">{{ item.kind }}{{ item.repeat !== 'once' ? ' · ' + item.repeat : '' }}
            {{ item.status === 'snoozed' ? ' · Snoozed' : '' }}</div>
        </div>
        <div class="flex flex-wrap gap-2">
          <button v-if="item.status === 'due'" class="act" @click="changeJob('/'+item.id+'/snooze')">Snooze 10 min</button>
          <button v-if="item.status === 'dismissed'" class="act" @click="changeJob('/'+item.id+'/restore')">Restore</button>
          <button v-else class="act" @click="changeJob('/'+item.id+'/dismiss')">{{ item.status === 'due' ? 'Dismiss' : 'Skip alert' }}</button>
          <button v-if="item.kind === 'Custom'" class="act danger" @click="cancel(item)">Delete reminder</button>
        </div>
      </div>
    </section>
    <div ref="maintenance" class="min-w-0"><MemoryJobs /></div>
  </div>
</template>
<style scoped>
.fields { display:grid; gap:12px; align-items:end; grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr)) }
.fields > * { min-width:0 }
.fields button { justify-self:start }
.jobs .line { display:flex; align-items:center }
.jobs .line > div { overflow-wrap:anywhere }
</style>
