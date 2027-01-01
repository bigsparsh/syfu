<script setup lang="ts">
import { watchEffect, onUnmounted, watch } from 'vue'
import { quarterApi, quarterNow, type Tick } from '../../lib/quarters'
import { due, formatTime, refreshJobs, stopJobs, changeJob } from '../../lib/jobs'
import { useWorkspace } from '../../lib/workspace'
import { useRoute } from 'vue-router'
const route = useRoute()
async function checkQuarter() {
  try { quarterNow.value = await quarterApi<Tick>('/tick', 'POST') }
  catch { /* Retry on the next poll. */ }
}
void checkQuarter()
useWorkspace(refreshJobs)
const timer = setInterval(refreshJobs, 15000)
const quarterTimer = setInterval(checkQuarter, 30000)
window.addEventListener('focus', refreshJobs)
onUnmounted(() => {
  clearInterval(timer)
  clearInterval(quarterTimer)
  stopJobs()
  window.removeEventListener('focus', refreshJobs)
})
const props = defineProps<{ center: boolean; unread: boolean; message: string }>()
const emit = defineEmits<{ count: [n: number]; clear: []; close: [] }>()
watch([due, () => props.message], () => {
  if (due.value.some(a => a.kind === 'Focus' && a.title === props.message)) emit('clear')
})
watchEffect(() => emit('count', due.value.length + Number(props.unread) + Number(!!props.message)))
</script>
<template>
  <section v-if="center || (due.length && route.params.section !== 'jobs')"
    :aria-label="center ? 'Notification center' : 'Due reminders'"
    :class="center ? 'panel max-h-[40dvh]' : 'max-h-40 px-4 bg-neutral-900'"
    class="planner shrink-0 overflow-auto" aria-live="polite">
    <div class="flex gap-3 justify-between items-center" v-if="center">
      <h2>Notifications</h2>
      <RouterLink to="/dashboard/jobs" @click="emit('close')" class="text-accent">Manage jobs</RouterLink>
      <button class="act" @click="emit('close')">Close</button>
    </div>
    <RouterLink class="line" v-if="center && unread" to="/dashboard/chat">Unread chat reply</RouterLink>
    <p v-if="!unread && !message && !due.length">You're all caught up.</p>
    <div class="line" v-for="item in due" :key="item.id">
      <RouterLink :to="item.route || '/dashboard/jobs'" class="grow break-words" @click="emit('close')">
        {{ item.kind }} · {{ item.title }} · {{ formatTime(item.at) }}
      </RouterLink>
      <button class="act" @click="changeJob('/'+item.id+'/snooze')">Snooze 10 min</button>
      <button class="act" @click="changeJob('/'+item.id+'/dismiss')">Dismiss</button>
    </div>
  </section>
  <div v-if="message" role="status" class="planner flex justify-between items-center px-4 py-1 bg-neutral-900">
    {{ message }}<button class="act" @click="emit('clear')">Dismiss notice</button>
  </div>
</template>
