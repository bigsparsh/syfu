<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { automation } from '../../lib/automation'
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
</script>
<template>
  <div
    v-if="visible.length"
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
