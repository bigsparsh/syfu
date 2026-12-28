<script setup lang="ts">
import { ref } from 'vue'
import { handle } from '../../lib/pointsApi'
import { invalidate, preferences } from '../../lib/workspace'

const props = defineProps<{ id: string; disabled: boolean; duration: string }>()
const emit = defineEmits<{ rate: [weight: number] }>()
const summary = ref('')
const pending = ref('')
const error = ref('')
const slot = ref<{ start: string; end: string; booked: boolean }>()
async function run(action: 'summary' | 'schedule', confirm?: string) {
  if (pending.value) return
  pending.value = action
  error.value = ''
  try {
    const response = await fetch('/api/videos/' + props.id + '/' + action, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: action === 'schedule'
        ? JSON.stringify({ start: preferences.start, end: preferences.end, confirm })
        : undefined,
    })
    if (action === 'summary') {
      summary.value = (await handle<{ summary: string }>(response)).summary
    } else {
      slot.value = await handle<{ start: string; end: string; booked: boolean }>(response)
      if (slot.value.booked) invalidate()
    }
  } catch (e) {
    if (action === 'schedule') slot.value = undefined
    error.value = e instanceof Error ? e.message : 'Please try again.'
  } finally {
    pending.value = ''
  }
}
</script>

<template>
  <details class="border-t border-white/10 pt-2 text-sm">
    <summary class="cursor-pointer text-sky-200">Summary, schedule & feedback</summary>
    <fieldset class="grid gap-3 min-w-0 mt-3" :disabled="disabled || !!pending">
      <p v-if="summary" class="whitespace-pre-line">{{ summary }}</p>
      <template v-else>
        <p>Send the video link to Gemini for a summary. API usage may apply.</p>
        <button class="act" @click="run('summary')">{{ pending === 'summary' ? 'Summarizing…' : 'Summarize video' }}</button>
      </template>
      <template v-if="slot">
        <p>{{ slot.booked ? 'Scheduled' : 'Free time' }} · {{ slot.start.slice(0, 10) }}
          {{ slot.start.slice(11, 16) }} – {{ slot.end.slice(11, 16) }}</p>
        <RouterLink v-if="slot.booked" class="underline" to="/dashboard/timetable">View timetable →</RouterLink>
        <div v-else class="flex flex-wrap gap-2">
          <button class="act primary" @click="run('schedule', slot.start)">Add to timetable</button>
          <button class="act" @click="slot = undefined">Cancel</button>
        </div>
      </template>
      <button v-else-if="duration" class="act" @click="run('schedule')">Find free time</button>
      <p v-else>Scheduling needs a known video length.</p>
      <p>Finished watching? Rate it to remove it from this list and tune future picks.</p>
      <div class="flex flex-wrap gap-2">
        <button class="act" @click="emit('rate', 1)">Useful</button>
        <button class="act" @click="emit('rate', -1)">Less like this</button>
      </div>
      <span role="alert" v-if="error">{{ error }}</span>
    </fieldset>
  </details>
</template>
