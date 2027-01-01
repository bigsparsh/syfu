<script setup lang="ts">
import { appearance, accents } from '../../lib/appearance'
import VideoPicks from './VideoPicks.vue'
import DesktopSettings from './DesktopSettings.vue'
import ScreenPrivacy from './ScreenPrivacy.vue'
import { desktop, screenControls } from '../../lib/desktop'
import { computed, reactive, ref } from 'vue'
import { preferences, savePreferences } from '../../lib/workspace'
import { useRoute } from 'vue-router'

const route = useRoute()
const categories = [
  { id: 'general', name: 'General' },
  { id: 'appearance', name: 'Appearance' },
  { id: 'videos', name: 'Videos & interests' },
  ...(desktop ? [
    { id: 'gemini', name: 'Gemini' },
    ...(screenControls ? [{ id: 'screens', name: 'Screen privacy' }] : []),
    { id: 'backup', name: 'Backup & recovery' },
  ] : []),
]
const section = computed(() => categories.find(c => c.id === route.query.section)?.id ?? 'general')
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
  <div class="settings-grid">
  <nav v-glide="section" class="glide" aria-label="Settings categories">
    <RouterLink v-for="c in categories" :key="c.id"
      :to="{ path: '/dashboard/settings', query: { section: c.id } }"
      custom v-slot="{ href, navigate }">
      <a :href="href" @click="navigate" class="act inline-flex items-center"
        :class="{ primary: section === c.id }" :aria-current="section === c.id ? 'page' : undefined">
        {{ c.name }}
      </a>
    </RouterLink>
    <RouterLink v-if="desktop" class="act inline-flex items-center" to="/dashboard/google?setup=1">
      Google accounts &amp; permissions &rarr;
    </RouterLink>
  </nav>
  <section v-if="section === 'appearance'" class="planner panel grid gap-4 max-w-xl">
    <h2>Appearance</h2>
    <label>Theme<select v-model="appearance.mode">
      <option value="dark">Dark</option><option value="light">Light</option>
      <option value="system">Follow system</option>
    </select></label>
    <fieldset><legend class="mb-2">Accent color</legend>
      <div class="flex flex-wrap gap-2">
        <button v-for="(colors, name) in accents" :key="name" class="act"
          :aria-pressed="appearance.accent === name" :class="{ primary: appearance.accent === name }"
          @click="appearance.accent = name">
          <span class="inline-block size-3 rounded-full border border-current" :style="{ background: colors[0] }"></span>
          {{ name }}
        </button>
      </div>
    </fieldset>
    <p>Changes apply immediately on this device.</p>
  </section>
  <form v-show="section === 'general'" class="planner panel grid gap-5 max-w-xl" @submit.prevent="save" @input="message = ''">
    <h2>Workspace preferences</h2>
    <p>Default hours for new timetable days, in local time.</p>
    <div class="grid grid-cols-2 gap-4">
      <label>Start<input type="time" required v-model="draft.start" /></label>
      <label>End<input type="time" required v-model="draft.end" /></label>
    </div>
    <h2 class="border-t border-white/10 pt-5">Layout</h2>
    <label><input type="checkbox" v-model="draft.collapsed" /> Start with the sidebar collapsed</label>
    <label><input type="checkbox" v-model="draft.compact" /> Compact planner rows</label>
    <button class="act primary justify-self-start">Save settings</button>
    <span role="status">{{ message }}</span>
  </form>
  <div v-show="section === 'videos'"><VideoPicks settings /></div>
  <ScreenPrivacy v-if="screenControls && section === 'screens'" />
  <DesktopSettings v-if="desktop" :section="section" />
  </div>
</template>
