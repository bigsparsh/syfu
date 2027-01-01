<script setup lang="ts">
import VideoPicks from './VideoPicks.vue'
import DesktopSettings from './DesktopSettings.vue'
import { desktop } from '../../lib/desktop'
import { reactive, ref } from 'vue'
import { preferences, savePreferences } from '../../lib/workspace'
const draft = reactive({ ...preferences })
const message = ref('')
function save() {
  if (draft.end <= draft.start) {
    message.value = 'End must be later than start.'
    return
  }
  try {
    savePreferences({ ...draft })
    message.value = 'Settings saved on this device.'
  } catch {
    message.value = 'Browser storage unavailable.'
  }
}
</script>
<template>
  <form class="planner panel grid gap-5 max-w-xl" @submit.prevent="save" @input="message = ''">
    <h2>Workspace preferences</h2>
    <p>Default hours for new timetable days, in local time.</p>
    <div class="grid grid-cols-2 gap-4">
      <label>Start<input type="time" required v-model="draft.start" /></label>
      <label>End<input type="time" required v-model="draft.end" /></label>
    </div>
    <label><input type="checkbox" v-model="draft.collapsed" /> Start with the sidebar collapsed</label>
    <label><input type="checkbox" v-model="draft.compact" /> Compact planner rows</label>
    <button class="act primary justify-self-start">Save settings</button>
    <span role="status">{{ message }}</span>
  </form>
  <VideoPicks settings />
  <RouterLink v-if="desktop" class="planner panel mt-3 block max-w-xl underline" to="/dashboard/google">Google accounts &amp; permissions →</RouterLink>
  <DesktopSettings v-if="desktop" />
</template>
