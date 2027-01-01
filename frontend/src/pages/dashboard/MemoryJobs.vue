<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { handle } from '../../lib/pointsApi'

type Job = {
  lane: 'local' | 'ai' | 'thoughts'
  enabled: boolean
  allowed: boolean
  running: boolean
  last: number | null
  next: number | null
  interval: number
  attempts: number
  pending: number | null
  failed: number
  drafts: number
}
const names = { local: 'Local summaries', ai: 'AI previews', thoughts: 'Local chat insights' }
const jobs = ref<Job[]>([])
const error = ref('')
const saving = ref('')
let timer: number
let sequence = 0
let polling = false
const stamp = (t: number | null) => t
  ? new Date(t * 1000).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'medium' })
  : '—'
function status(job: Job) {
  if (!job.allowed) return 'Consent required'
  if (job.running) return 'Running'
  if (!job.enabled) return 'Paused'
  if (job.next === null) return 'Needs retry'
  if (job.next <= Date.now() / 1000) return 'Queued'
  if (job.attempts) return 'Retry scheduled'
  return 'Scheduled'
}
async function load(path = '') {
  if (!path && (polling || saving.value)) return
  const id = ++sequence
  if (path) saving.value = path
  else polling = true
  try {
    const rows = await handle<Job[]>(await fetch('/api/maintenance' + path, {
      method: path ? 'POST' : 'GET', cache: 'no-store',
    }))
    if (id === sequence) {
      jobs.value = rows
      error.value = ''
    }
  } catch (e) {
    if (id === sequence) error.value = String(e)
  } finally {
    if (path) saving.value = ''
    else polling = false
  }
}
function act(job: Job, action: string) {
  if (action === 'resume' && job.lane === 'ai' &&
    !confirm('Start now and send activity counts to Gemini every 15 minutes when eligible records exist? Drafts still need approval.')) return
  if (action === 'resume' && job.lane === 'thoughts' &&
    !confirm('Process existing and future chats with local Qwen3 4B and automatically save linked Markdown notes in the shared vault?')) return
  void load('/' + job.lane + '/' + action)
}
onMounted(() => {
  void load()
  timer = window.setInterval(() => { if (!document.hidden) void load() }, 3000)
})
onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <section class="panel grid gap-3 min-w-0" aria-label="Memory maintenance">
    <h2>Memory maintenance</h2>
    <p class="text-sm">Schedules run while the SYFU service is running. Overdue work resumes on startup.
      Pausing stops future scheduled runs. An active request may finish.</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="grid gap-3 md:grid-cols-2">
      <article v-for="job in jobs" :key="job.lane" class="panel grid gap-3 content-start min-w-0"
        :aria-label="names[job.lane]">
        <header class="flex gap-2 flex-wrap items-center justify-between">
          <h3 class="font-semibold">{{ names[job.lane] }}</h3>
          <span class="text-sm text-accent" role="status">{{ status(job) }}</span>
        </header>
        <p class="text-sm">{{ job.lane === 'ai'
          ? 'Gemini receives action counts only. Each draft needs approval.'
          : job.lane === 'thoughts' ? 'Ollama · Qwen3 4B. Automatically save decisions, preferences, ideas and next actions from chats to the vault.'
          : 'Summarize productivity activity and any chats not handled by local insights.' }}
          {{ job.interval === 60 ? 'Every minute.' : 'Every ' + job.interval / 60 + ' minutes.' }}</p>
        <dl class="grid grid-cols-2 gap-3 text-sm tabular-nums">
          <div><dt>Pending records</dt><dd>{{ job.pending ?? 'Unavailable' }}</dd></div>
          <div><dt>Failed records</dt><dd>{{ job.failed }}</dd></div>
          <div><dt>Last success</dt><dd>{{ stamp(job.last) }}</dd></div>
          <div><dt>Next run</dt><dd>{{ job.running ? 'After this run' : job.next === 0 ? 'Now' : stamp(job.next) }}</dd></div>
        </dl>
        <p v-if="job.attempts" class="text-sm">Failed attempts · {{ job.attempts }}.
          {{ job.lane === 'ai' ? 'Check Gemini settings and workspace access.' : job.lane === 'thoughts' ? 'Check Ollama and run ollama pull qwen3:4b.' : 'Check workspace access.' }}
          {{ job.enabled && job.next === null ? 'Automatic retries stopped.' : '' }}</p>
        <p v-if="job.failed && !job.attempts" class="text-sm">Check Memory for records needing repair before retrying.</p>
        <div class="flex flex-wrap items-center gap-2">
          <button v-if="job.allowed" class="act" :disabled="!!saving"
            @click="act(job, job.enabled ? 'pause' : 'resume')">{{ job.enabled ? 'Pause' : 'Resume' }}</button>
          <template v-if="job.enabled">
            <button class="act" :disabled="!!saving || job.running || job.next === 0" @click="act(job, 'run')">Run now</button>
            <button v-if="job.attempts || job.failed" class="act" :disabled="!!saving || job.running" @click="act(job, 'retry')">Retry</button>
          </template>
          <RouterLink class="underline text-sm" :to="job.lane === 'ai' || job.failed ? '/dashboard/memory?tab=processing' : '/dashboard/memory'">{{ !job.allowed ? 'Enable in Memory'
            : job.drafts ? 'Review drafts (' + job.drafts + ')' : 'Open Memory' }}</RouterLink>
        </div>
      </article>
    </div>
    <small>Pending includes unread records before filtering. Failed runs retry after 30 seconds, 1 minute and 2 minutes.</small>
  </section>
</template>
<style scoped>
dt { opacity: .7 }
dd { overflow-wrap: anywhere }
</style>
