<script setup lang="ts">
import { ref, watch } from 'vue'
import { automation, type Plan } from '../../lib/automation'
import { today, preferences, useWorkspace } from '../../lib/workspace'
import { listTasks } from '../../lib/tasksApi'
import { listProjects } from '../../lib/projectsApi'
const day = ref(today()),
  result = ref<Plan>(),
  status = ref(''),
  busy = ref(false)
const tips = ref<string[]>([])
watch(day, () => {
  result.value = undefined
  status.value = ''
})
async function preview(apply = false) {
  if (busy.value) return
  busy.value = true
  status.value = ''
  try {
    const data = await automation<Plan>('plan', 'POST', {
      day: day.value,
      start: preferences.start,
      end: preferences.end,
      accept: apply ? result.value?.planned : null,
    })
    result.value = apply ? undefined : data
    if (apply) status.value = 'Added ' + data.planned.length + ' slots to your timetable.'
  } catch (e) {
    status.value = String(e)
    result.value = undefined
  } finally {
    busy.value = false
  }
}
async function personalize() {
  result.value = undefined
  try {
    const [tasks, projects] = await Promise.all([listTasks(), listProjects()])
    const open = tasks.filter((t) => !t.completed)
    const overdue = open.filter((t) => t.deadline && Date.parse(t.deadline) < Date.now())
    const heaviest = projects
      .map((p) => ({
        title: p.title,
        minutes: open.filter((t) => t.project_id === p.id).reduce((n, t) => n + t.minutes, 0),
      }))
      .sort((a, b) => b.minutes - a.minutes)[0]
    const next = open.filter((t) => t.priority === 'important' && !t.deadline)[0]
    tips.value = []
    const hours = Array<number>(24).fill(0)
    for (const task of tasks) {
      if (!task.completedAt) continue
      const hour = new Date(task.completedAt).getHours()
      hours[hour] = (hours[hour] ?? 0) + 1
    }
    const peak = Math.max(...hours)
    if (peak >= 3 && open.length) {
      const hour = hours.indexOf(peak)
      tips.value.push(
        'You finished ' +
          peak +
          ' tasks between ' +
          hour +
          ':00 and ' +
          (hour + 1) +
          ':00. Try that hour for your next priority.',
      )
    }
    if (overdue.length)
      tips.value.push(
        'Reschedule ' + overdue.length + ' overdue task(s), including ' + overdue[0]!.title + '.',
      )
    if (next) tips.value.push('Set a deadline for your important task “' + next.title + '”.')
    if (heaviest?.minutes)
      tips.value.push(
        heaviest.title +
          ' has the most remaining work (' +
          heaviest.minutes +
          ' min). Reserve a focus block for it.',
      )
    if (!open.length) tips.value.push('No open tasks. Add one to plan your day.')
  } catch (e) {
    status.value = String(e)
  }
}
useWorkspace(personalize)
</script>
<template>
  <section class="planner grid gap-4">
    <div class="panel">
      <h2>Daily planner</h2>
      <p>
        Uses your timetable or {{ preferences.start }} – {{ preferences.end }}. Earlier deadlines come
        first, then priority. Existing bookings stay in place.
      </p>
      <div class="flex gap-3 flex-wrap items-end mt-4">
        <label>Plan date<input type="date" v-model="day" :min="today()" :disabled="busy" /></label>
        <button class="act primary" :disabled="busy || !day" @click="preview()">Preview plan</button>
        <RouterLink class="act" to="/dashboard/timetable">Timetable →</RouterLink>
      </div>
      <div role="status" class="mt-4">{{ status }}</div>
      <template v-if="result">
        <h2>Available window · {{ result.start.slice(0, 5) }} – {{ result.end.slice(0, 5) }}</h2>
        <div class="line" v-for="slot in result.planned" :key="slot.id">
          <time class="tabular-nums">{{ slot.start.slice(0, 5) }} – {{ slot.end.slice(0, 5) }}</time>
          <strong class="grow">{{ slot.title }}</strong
          ><small v-if="slot.deadline">Due {{ new Date(slot.deadline).toLocaleString() }}</small>
        </div>
        <p v-for="(reason, i) in result.skipped" :key="i">{{ reason }}</p>
        <button
          v-if="result.planned.length"
          class="act primary mt-4"
          :disabled="busy"
          @click="preview(true)"
        >
          Apply plan
        </button>
        <p v-else>No additional tasks fit this day.</p>
      </template>
    </div>
    <div class="panel">
      <h2>Based on your workload</h2>
      <RouterLink class="line" v-for="tip in tips" :key="tip" to="/dashboard/tasks"
        >{{ tip }} →</RouterLink
      >
      <p v-if="!tips.length">No urgent changes suggested.</p>
    </div>
  </section>
</template>
