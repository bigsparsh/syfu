<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { google, type Status, type Entry } from '../../lib/google'
const totals = ref({ mail: 0, tasks: 0, events: 0 })
const next = ref('')
const connected = ref(false)
onMounted(async () => {
  try {
    const { accounts } = await google<Status>()
    const upcoming: Entry[] = []
    for (const a of accounts) {
      connected.value = true
      const list = (s: string) => google<Entry[]>('/' + a.id + '/items/' + s)
      if (a.permissions.gmail)
        totals.value.mail += (await list('gmail')).filter((x) => x.important).length
      if (a.permissions.tasks)
        totals.value.tasks += (await list('tasks')).filter((x) => !x.done).length
      if (a.permissions.calendar)
        upcoming.push(...(await list('calendar')).filter((x) => Date.parse(x.end!) > Date.now()))
    }
    totals.value.events = upcoming.length
    const first = upcoming.sort((a, b) => a.start!.localeCompare(b.start!))[0]
    if (first) next.value = first.start!.replace('T', ' ') + ' · ' + first.title
  } catch {
    /* Setup remains accessible from Google. */
  }
})
</script>
<template>
  <RouterLink to="/dashboard/google" class="panel block mt-3">
    <h2>Google Workspace ↗</h2>
    <p v-if="connected">
      {{ totals.mail }} important emails · {{ totals.tasks }} open Google tasks ·
      {{ totals.events }} upcoming events
    </p>
    <p v-else>Connect Google services and choose what SYFU can access.</p>
    <strong v-if="next">{{ next }}</strong>
  </RouterLink>
</template>
