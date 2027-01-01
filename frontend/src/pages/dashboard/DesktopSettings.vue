<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { handle } from '../../lib/pointsApi'
import { downloadBackup } from '../../lib/desktop'
defineProps<{ section: string }>()
type Config = { saved: boolean; environment: boolean; model: string; defaults: string[] }
const state = ref<Config>()
const key = ref(''),
  model = ref(''),
  message = ref(''),
  busy = ref(false)
const workspace = sessionStorage.getItem('workspace')
async function change(method = 'GET') {
  busy.value = true
  try {
    state.value = await handle<Config>(
      await fetch('/api/provider', {
        method,
        headers: { 'Content-Type': 'application/json' },
        body:
          method === 'PUT'
            ? JSON.stringify({ model: model.value.trim(), key: key.value.trim() || null })
            : undefined,
      }),
    )
    model.value = state.value.model
    message.value =
      method === 'GET' ? '' : method === 'DELETE' ? 'Saved key removed.' : 'Configuration saved.'
  } catch (e) {
    message.value = String(e)
  } finally {
    busy.value = false
    key.value = ''
  }
}
onMounted(() => change())
const backupMessage = ref('')
async function backup() {
  busy.value = true
  try {
    await downloadBackup()
    backupMessage.value = 'Backup download started.'
  } catch (e) {
    backupMessage.value = String(e)
  } finally {
    busy.value = false
  }
}
async function quit() {
  if (!confirm('Quit the local SYFU service?')) return
  const res = await fetch('/api/desktop/quit', { method: 'POST' })
  if (res.ok) document.body.textContent = 'SYFU has stopped. You can close this window.'
}
</script>
<template>
  <section v-show="section === 'gemini'" class="planner panel grid gap-4 max-w-xl">
    <h2>Gemini</h2>
    <p v-if="state">
      {{
        state.saved
          ? 'Key saved in OS credential store'
          : state.environment
            ? 'Using environment credentials'
            : 'Local mode · No key saved'
      }}
    </p>
    <p>
      Chat sends your requests and relevant memories to Gemini. Leave the key blank to keep your current
      credentials.
    </p>
    <div class="field-grid">
    <label>API key<input type="password" autocomplete="off" v-model="key" maxlength="500" /></label>
    <label
      >Model override<input v-model="model" maxlength="100" :placeholder="state?.defaults.join(' → ')"
    /></label>
    </div>
    <div class="flex gap-2 flex-wrap">
      <button class="act primary" :disabled="busy" @click="change('PUT')">Save provider</button>
      <button class="act danger" :disabled="busy" v-if="state?.saved" @click="change('DELETE')">
        Remove saved key
      </button>
    </div>
    <p role="status">{{ message }}</p>
  </section>
  <section v-show="section === 'backup'" class="planner panel grid gap-4 max-w-xl">
    <h2>Backup and recovery</h2>
    <p>{{ workspace }}</p>
    <p>
      Backups contain unencrypted conversations, research and activity logs. Store them privately. Your
      OS key is excluded. Finish pending work first.
    </p>
    <button class="act" :disabled="busy" @click="backup">Download backup</button>
    <p>
      To restore, quit SYFU and run Restore from your application folder. Use a trusted backup ZIP. The
      previous workspace is kept separately.
    </p>
    <p role="status">{{ backupMessage }}</p>
    <button class="act danger" @click="quit">Quit SYFU</button>
  </section>
</template>
