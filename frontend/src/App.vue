<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import PdfPrompt from './pages/dashboard/PdfPrompt.vue'
import { desktop } from './lib/desktop'
const router = useRouter()
const welcome = ref(desktop && !localStorage.getItem('syfu.welcome'))
function start(settings: boolean) {
  localStorage.setItem('syfu.welcome', '1')
  welcome.value = false
  void router.replace(settings ? '/dashboard/settings' : '/dashboard')
}
</script>
<template>
  <main v-if="welcome" class="min-h-screen grid place-items-center p-6">
    <section class="planner panel max-w-lg grid gap-5">
      <h2>SYFU · Desktop</h2>
      <h1 class="sora text-3xl font-bold">Welcome to your workspace</h1>
      <p>
        Start with a task, preview your day in Suggestions, and track progress in Analytics. Your
        workspace stays on this computer.
      </p>
      <p>
        Gemini is optional. Chat shares relevant context with your provider. Configure a key, working
        hours and backups in Settings.
      </p>
      <div class="flex flex-wrap gap-2">
        <button class="act primary" @click="start(false)">Start locally</button>
        <button class="act" @click="start(true)">Open settings</button>
      </div>
    </section>
  </main>
  <router-view v-else />
  <PdfPrompt v-if="desktop && !welcome" />
</template>
