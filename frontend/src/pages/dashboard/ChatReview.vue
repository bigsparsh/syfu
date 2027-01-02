<template>
  <section v-if="proposal" class="my-3 rounded-xl border border-white/15 p-3 space-y-3">
    <strong>Review · {{ proposal.action.replaceAll('_', ' ') }}</strong>
    <p v-if="external">This changes your Google account and may notify other people.</p>
    <p v-else-if="proposal.action.startsWith('ai_') || proposal.action === 'google_assist'">
      This shares relevant data with the configured AI provider.
    </p>
    <div v-if="proposal.action==='schedule_reminder'" class="grid gap-1">
      <strong>{{proposal.params.title}}</strong>
      <span>{{String(proposal.params.at).replace('T',' ')}} local time · {{proposal.params.repeat}}</span>
      <small>Notification job · Keep SYFU running for live alerts.</small>
      <RouterLink v-if="status==='Reminder scheduled'" class="text-accent" to="/dashboard/jobs">View in Jobs →</RouterLink>
    </div>
    <pre v-else class="whitespace-pre-wrap [overflow-wrap:anywhere] text-xs">{{ JSON.stringify(proposal.params, null, 2) }}</pre>
    <div v-if="!status" class="flex flex-wrap gap-2">
      <button type="button" class="bg-accent text-black rounded-lg px-3 py-2" @click="approve">
        {{ external && proposal.params.service === 'gmail' ? 'Send email' : 'Approve and run' }}
      </button>
      <button type="button" class="px-3 py-2" @click="status = 'Dismissed'">Dismiss</button>
    </div>
    <p v-else role="status" class="whitespace-pre-wrap">{{ status }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { invalidate, savePreferences } from '../../lib/workspace'
import { refreshJobs } from '../../lib/jobs'
import { appearance } from '../../lib/appearance'
import type { ToolEvent } from '../../lib/chatApi'

const props = defineProps<{ call: ToolEvent }>()
const status = ref('')
const proposal = computed(() => {
  if (!props.call.reviewToken || !props.call.result) return null
  try {
    return JSON.parse(props.call.result) as { action: string; params: Record<string, unknown> }
  } catch {
    return null
  }
})
const external = computed(() => proposal.value?.action === 'google_publish')
async function approve() {
  if (!proposal.value || status.value) return
  status.value = 'Running…'
  try {
    const response = await fetch('/api/chat/review', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token: props.call.reviewToken, command: proposal.value }),
    })
    const data = await response.json()
    if (!response.ok || !data.completed) {
      status.value = typeof data.detail === 'string' ? data.detail : 'Could not verify completion. Check before retrying.'
      return
    }
    if (proposal.value.action === 'display') {
      const { start, end, compact, collapsed, mode, accent } = data.result
      savePreferences({ start, end, compact, collapsed })
      Object.assign(appearance, { mode, accent })
    }
    invalidate()
    if (proposal.value.action === 'schedule_reminder') {
      status.value = 'Reminder scheduled'
      void refreshJobs()
      return
    }
    status.value = data.result ? JSON.stringify(data.result, null, 2) : 'Completed'
  } catch {
    status.value = 'Connection lost. Check whether the action completed before retrying.'
  }
}
</script>
