<script setup lang="ts">
import { ref, watch } from 'vue'
import { handle } from '../../lib/pointsApi'

type Safety = {
  invalid: string[]
  enabled: boolean
  drafts: { id: string; summary: string; path: string; counts: Record<string, number> }[]
  revisions: { id: string; created: string; label: string }[]
}
const props = defineProps<{ notes: unknown[]; history: boolean }>()
const emit = defineEmits(['changed'])
const state = ref<Safety>()
const busy = ref(false)
const message = ref('')
const preview = ref<{ id: string; files: Record<string, string | null> }>()
const api = async <T,>(path = '', method = 'GET') =>
  handle<T>(await fetch('/api/memory/safety' + path, { method, cache: 'no-store' }))

let request = 0
async function refresh() {
  const id = ++request
  try {
    const data = await api<Safety>()
    if (id === request) state.value = data
  } catch (err) {
    message.value = String(err)
  }
}
watch(() => props.notes, refresh, { immediate: true })

async function run(path: string, question = '', method = 'POST') {
  if (busy.value || (question && !window.confirm(question))) return
  busy.value = true
  message.value = ''
  preview.value = undefined
  try {
    if (method === 'GET') {
      preview.value = { id: path.split('/').pop()!, files: await api<Record<string, string | null>>(path) }
      return
    }
    const result = await api<{ status?: string }>(path, method)
    if (result.status) {
      const messages: Record<string, string> = {
        busy: 'A preview is already running.',
        empty: 'No new activity.',
        excluded: 'No eligible actions in this batch. Try the next batch.',
        pending: 'Draft ready for review.',
        disabled: 'AI previews are off.',
      }
      message.value = messages[result.status] ?? ''
    }
    await refresh()
    if (path.includes('approve=true') || path.startsWith('/history/')) {
      emit('changed')
      message.value = path.startsWith('/history/') ? 'Version restored.' : 'Note saved.'
    }
  } catch (err) {
    message.value = String(err)
    await refresh()
  } finally {
    busy.value = false
  }
}
function toggle() {
  const enabled = !state.value?.enabled
  return run('/consent?enabled=' + enabled, enabled
    ? 'Allow Gemini to receive action counts when you or the standalone worker request a preview?'
    : 'Disable AI previews and discard all pending drafts?')
}
</script>

<template>
  <div class="panel grid gap-3 min-w-0">
    <p role="status" v-if="message">{{ message }}</p>
    <template v-if="state">
      <template v-if="!history">
      <details v-if="state.invalid.length">
        <summary class="cursor-pointer">Activity records needing repair ({{ state.invalid.length }})</summary>
        <p>Correct the indicated JSON lines in the workspace logs folder without inserting or removing lines.
          Run the affected summary or preview again to retry. Other records continue processing.</p>
        <p v-for="source in state.invalid" :key="source">{{ source }}</p>
      </details>
      <h2>AI previews · {{ state.enabled ? 'On' : 'Off' }}</h2>
      <p>Separate from local summaries. Each run checks up to five existing or new activity records.
        Gemini receives only counts by action type. Chat text, titles and note contents stay out of the request.
        Review each draft before saving it as a new Markdown note. Manage recurring previews in Jobs.</p>
      <div class="flex flex-wrap gap-2">
        <button class="act" :disabled="busy" @click="toggle">{{ state.enabled ? 'Disable' : 'Enable' }} AI previews</button>
        <button v-if="state.enabled" class="act" :disabled="busy" @click="run('/preview')">Generate preview</button>
      </div>
      <article v-for="draft in state.drafts" :key="draft.id" class="panel grid gap-2 min-w-0">
        <small class="break-all">{{ draft.path }}</small>
        <span v-for="(count, action) in draft.counts" :key="action">{{ action }} × {{ count }}</span>
        <p class="whitespace-pre-wrap break-words">{{ draft.summary }}</p>
        <div class="flex gap-2">
          <button class="act" :disabled="busy" @click="run('/drafts/' + draft.id + '?approve=true')">Save new note</button>
          <button class="act" :disabled="busy" @click="run('/drafts/' + draft.id + '?approve=false')">Discard</button>
        </div>
      </article>
      </template>
      <details v-else open @toggle="preview = undefined">
        <summary class="cursor-pointer">Revision history ({{ state.revisions.length }})</summary>
        <p class="my-3">Edited and deleted notes stay here until cleared. These copies are excluded from recall. Existing backups are unaffected.</p>
        <button v-if="state.revisions.length" class="act" :disabled="busy"
          @click="run('/history', 'Permanently clear all revision history?', 'DELETE')">Clear history</button>
        <div v-for="row in state.revisions" :key="row.id" class="mt-3">
          <button class="act break-all" :disabled="busy" @click="run('/history/' + row.id, '', 'GET')">
            Review · {{ row.label }} · {{ new Date(row.created).toLocaleString() }}
          </button>
          <div v-if="preview?.id === row.id" class="panel mt-2">
            <div v-for="(body, name) in preview.files" :key="name" class="break-all">
              <strong>{{ name }}</strong>
              <p class="whitespace-pre-wrap">{{ body === null ? 'This file or note will be removed.' : body || '(empty)' }}</p>
            </div>
            <button class="act mt-2" :disabled="busy" @click="run('/history/' + row.id, 'Apply all changes shown here?')">Restore version</button>
          </div>
        </div>
      </details>
    </template>
  </div>
</template>
