<script setup lang="ts">
import { watchEffect, computed, onUnmounted, ref } from 'vue'
import { automation } from '../../lib/automation'
import { quarterApi, quarterNow, type Tick } from '../../lib/quarters'
const transition = ref('')
let previous: Tick | undefined
async function checkQuarter() {
  try {
    const next = await quarterApi<Tick>('/tick', 'POST')
    quarterNow.value = next
    if (!next.notify) transition.value = ''
    else if (previous?.enabled && (previous.day !== next.day || previous.active !== next.active)) {
      transition.value = [
        previous.active !== null ? previous.name + ' ended' : '',
        next.active !== null ? 'Q' + (next.active + 1) + ' · ' + next.name + ' started' : ''
      ].filter(Boolean).join(' · ')
    }
    previous = next
  } catch { /* retry on the next poll */ }
}
void checkQuarter()
const quarterTimer = setInterval(checkQuarter,30000)
onUnmounted(() => clearInterval(quarterTimer))
import { useWorkspace } from '../../lib/workspace'
type Alert = { id: string; title: string; deadline: string }
const alerts = ref<Alert[]>([])
const now = ref(Date.now())
const key = (a: Alert) => 'syfu.reminder.' + a.id + '.' + a.deadline
const local = ref<Record<string, number>>({})
const visible = computed(() =>
  alerts.value.filter((a) => {
    const id = key(a)
    if (id in local.value) return local.value[id]! <= now.value
    try {
      return Number(localStorage.getItem(id) || 0) <= now.value
    } catch {
      return true
    }
  }),
)
function dismiss(a: Alert, minutes: number) {
  const until = minutes ? Date.now() + minutes * 60000 : Number.MAX_SAFE_INTEGER
  local.value[key(a)] = until
  try {
    localStorage.setItem(key(a), String(until))
  } catch {
    /* keep the choice for this session */
  }
  now.value = Date.now()
}
async function load() {
  try {
    alerts.value = await automation<Alert[]>('alerts')
    now.value = Date.now()
  } catch {
    /* retry next poll */
  }
}
useWorkspace(load)
const timer = setInterval(load, 30000)
onUnmounted(() => clearInterval(timer))
const props = defineProps<{ center: boolean; unread: boolean; message: string }>()
const emit = defineEmits<{ count: [n: number]; clear: []; close: [] }>()
watchEffect(() => emit('count', visible.value.length + Number(props.unread) +
  Number(!!transition.value) + Number(!!props.message)))
</script>
<template>
  <section v-if="center" aria-label="Notification center" class="planner panel shrink-0 max-h-[40dvh] overflow-auto">
    <div class="flex justify-between"><h2>Notifications</h2><button class="act" @click="emit('close')">Close</button></div>
    <RouterLink class="line" v-if="unread" to="/dashboard/chat">Unread chat reply</RouterLink>
    <p v-if="!unread && !message && !visible.length && !transition">You're all caught up.</p>
    <div class="line" v-for="item in visible" :key="key(item)">
      <RouterLink to="/dashboard/tasks">{{ item.title }} · {{ new Date(item.deadline).toLocaleString() }}</RouterLink>
      <button class="act" @click="dismiss(item, 10)">Snooze 10 min</button>
      <button class="act" @click="dismiss(item, 0)">Dismiss</button>
    </div>
    <RouterLink v-if="transition" class="line" to="/dashboard/timetable">{{ transition }}</RouterLink>
  </section>
  <div v-if="message" role="status" class="planner flex justify-between items-center px-4 py-1 bg-neutral-900">
    {{ message }}<button class="act" @click="emit('clear')">Dismiss notice</button>
  </div>
  <div v-if="transition && !center" role="status" class="planner bg-sky-950 text-white flex justify-between p-3">
    <RouterLink to="/dashboard/timetable">{{ transition }}</RouterLink>
    <button class="act" @click="transition=''">Dismiss</button>
  </div>
  <div
    v-if="visible.length && !center"
    class="planner max-h-40 overflow-auto shrink-0 px-4 bg-amber-950"
    role="status"
  >
    <div class="line" v-for="item in visible" :key="key(item)">
      <RouterLink to="/dashboard/tasks" class="grow"
        >Reminder · {{ item.title }} · due {{ new Date(item.deadline).toLocaleString() }}</RouterLink
      >
      <button class="act" @click="dismiss(item, 10)">Snooze 10 min</button
      ><button class="act" @click="dismiss(item, 0)">Dismiss</button>
    </div>
  </div>
</template>
