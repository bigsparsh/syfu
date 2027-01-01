<script setup lang="ts">
import { ref, onUnmounted } from 'vue'
import {
  google,
  blank,
  names,
  serviceGroups,
  accountFilter,
  type Account,
  type Status,
} from '../../lib/google'
const props = defineProps<{ status: Status }>()
const emit = defineEmits<{ reload: [] }>()
const selected = ref('')
const flags = ref(blank())
const auto = ref(false)
const message = ref('')
const working = ref(false)
const signin = ref('')
let poll = 0
onUnmounted(() => clearInterval(poll))
function edit(a?: Account) {
  selected.value = a?.id || ''
  flags.value = Object.assign(blank(), JSON.parse(JSON.stringify(a?.permissions || {})))
  auto.value = !!a?.auto
  message.value = ''
}
async function run(fn: () => Promise<void>) {
  working.value = true
  message.value = ''
  try {
    await fn()
  } catch (e) {
    message.value = String(e)
  } finally {
    working.value = false
  }
}
async function configure(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  input.value = ''
  await run(async () => {
    let data
    try {
      data = JSON.parse(await file.text()).installed
    } catch {
      throw Error('Choose a Desktop client JSON file.')
    }
    if (!data?.client_id || !data?.client_secret) throw Error('Choose a Desktop client JSON file.')
    await google('/client', 'PUT', { client_id: data.client_id, client_secret: data.client_secret })
    message.value = 'Desktop client saved in the operating system credential store.'
    emit('reload')
  })
}
function authorize() {
  void run(async () => {
    const result = await google<{ ticket: string; url: string }>(
      '/connect?uid=' + selected.value,
      'POST',
      { permissions: flags.value, auto: auto.value },
    )
    signin.value = result.url
    clearInterval(poll)
    poll = window.setInterval(async () => {
      try {
        const { status } = await google<{ status: string }>('/sign-in/' + result.ticket)
        if (!status) return
        clearInterval(poll)
        signin.value = ''
        if (status === 'Connected') {
          edit()
          emit('reload')
        }
        message.value = status
      } catch (e) {
        clearInterval(poll)
        message.value = String(e)
      }
    }, 1800)
  })
}
function save() {
  void run(async () => {
    await google('/' + selected.value + '/preferences', 'PUT', {
      permissions: flags.value,
      auto: auto.value,
    })
    emit('reload')
    message.value = 'Local permissions updated.'
  })
}
function disconnect() {
  if (
    !confirm(
      'Remove this account, cached items, photos and local Google credentials? Imported tasks, chats and saved memories remain.',
    )
  )
    return
  void run(async () => {
    await google('/' + selected.value, 'DELETE')
    accountFilter.value = ''
    edit()
    emit('reload')
    message.value = 'Disconnected locally. You can revoke access in your Google account.'
  })
}
</script>

<template>
  <section class="panel grid gap-4 max-w-4xl">
    <h2>Connect Google · Desktop setup</h2>
    <details :open="!status.configured">
      <summary class="cursor-pointer">
        1 · {{ status.configured ? 'OAuth client configured' : 'Set up your Google Cloud project' }}
      </summary>
      <ol class="list-decimal pl-6 mt-3 grid gap-2">
        <li>
          In
          <a
            class="underline"
            href="https://console.cloud.google.com/apis/library"
            target="_blank"
            rel="noreferrer"
            >Google Cloud</a
          >, enable the APIs you need. Use the Photos Picker API for Photos. Enable Drive API for
          Docs, Sheets and Slides as well.
        </li>
        <li>
          Set up Google Auth Platform branding and audience. Add your Google address as a test user
          if the app is in testing.
        </li>
        <li>
          Under
          <a
            class="underline"
            href="https://console.cloud.google.com/auth/clients"
            target="_blank"
            rel="noreferrer"
            >Clients</a
          >, create a Desktop app and download its JSON. Import it here. Keep the file private.
        </li>
      </ol>
      <label class="mt-3"
        >Desktop OAuth JSON<input type="file" accept=".json" @change="configure"
      /></label>
    </details>
    <fieldset class="grid gap-3 min-w-0" :disabled="working || !status.configured">
      <h2>2 · Choose permissions</h2>
      <div class="flex flex-wrap gap-2">
        <button class="act" :class="{ primary: !selected }" @click="edit()">Add account</button>
        <button
          class="act"
          v-for="a in status.accounts"
          :key="a.id"
          :class="{ primary: selected === a.id }"
          @click="edit(a)"
        >
          {{ a.email }}
        </button>
      </div>
      <p>
        Read caches items on this device. Write enables reviewed changes. AI allows sending selected
        content to Gemini. Memory allows saving selected text for future recall. Chat conversations
        can also be logged and recalled.
      </p>
      <p>
        Chat search lets the assistant refresh this service and send matching snippets to Gemini. For Gmail this includes online searches of older and archived mail.
        Chat content also lets it open matching items and send text previews to Gemini. Photos
        include imported details and saved analysis only. Results can remain in chat history. SYFU checks before sending
        mail, inviting people or changing Google files.
      </p>
      <div class="overflow-auto">
        <table class="permissions w-full text-sm">
          <thead>
            <tr>
              <th class="text-left">Service</th>
              <th>Read</th>
              <th>Write</th>
              <th>AI</th>
              <th>Memory</th>
              <th>Chat search</th>
              <th>Chat content</th>
            </tr>
          </thead>
          <tbody v-for="group in serviceGroups" :key="group.name">
            <tr><th scope="rowgroup" colspan="7" class="text-left py-2 text-blue-200">{{ group.name }}</th></tr>
            <tr v-for="s in group.items" :key="s" class="border-t border-white/10">
              <td class="py-3">{{ names[s] }}</td>
              <td
                v-for="k in ['read', 'write', 'ai', 'memory', 'chat', 'content'] as const"
                :key="k" :data-permission="k === 'content' ? 'Chat content' : k === 'chat' ? 'Chat search' : k === 'ai' ? 'AI' : k"
                class="text-center"
              >
                <input
                  v-if="s !== 'photos' || k !== 'write'"
                  type="checkbox"
                  :aria-label="names[s] + ' ' + k"
                  v-model="flags[s][k]"
                  :disabled="(k !== 'read' && !flags[s].read) || (k === 'chat' && !flags[s].ai) || (k === 'content' && (!flags[s].ai || !flags[s].chat))"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <label
        ><input type="checkbox" v-model="auto" /> Refresh every 15 minutes while SYFU runs</label
      >
      <p>
        Photos are imported only from your selection. Workspace file tabs use Drive metadata to list
        files. Google cache and credentials are excluded from SYFU backups. Removing read access
        clears that service's cache.
      </p>
      <div class="flex flex-wrap gap-2">
        <button class="act primary" @click="authorize">
          {{ selected ? 'Reconnect with Google' : 'Connect Google' }}
        </button>
        <button class="act" v-if="selected" @click="save">Save local permissions</button>
        <button class="act" v-if="selected" @click="disconnect">Disconnect</button>
      </div>
    </fieldset>
    <a
      v-if="signin"
      :href="signin"
      class="act primary justify-self-start"
      target="_blank"
      rel="noreferrer"
      >3 · Continue in Google →</a
    >
    <p role="status">{{ message }}</p>
    <a
      href="https://myaccount.google.com/connections"
      class="underline"
      target="_blank"
      rel="noreferrer"
      >Manage Google grants ↗</a
    >
  </section>
</template>

<style scoped>
@media (max-width: 640px) {
  .permissions, .permissions tbody, .permissions th { display: block }
  .permissions thead { display: none }
  .permissions tr { display: flex; flex-wrap: wrap; gap: 8px; padding-bottom: 10px }
  .permissions td:first-child { width: 100%; font-weight: 600; padding-bottom: 0 }
  .permissions td[data-permission]:has(input) {
    display: grid; justify-items: center; gap: 6px; font-size: 12px;
  }
  .permissions td[data-permission]:has(input)::before {
    content: attr(data-permission); text-transform: capitalize;
  }
  .permissions input { width: 18px; height: 18px }
}
</style>
