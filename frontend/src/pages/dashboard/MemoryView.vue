<script setup lang="ts">
import ActivityMemory from './ActivityMemory.vue'
import ScreenContext from './ScreenContext.vue'
import { desktop, screenControls } from '../../lib/desktop'
import Icon from '../../components/Icon.vue'
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { useRoute } from 'vue-router'
import { computed, ref } from 'vue'
import { handle } from '../../lib/pointsApi'
import { useWorkspace } from '../../lib/workspace'
import ActionForm from './ActionForm.vue'

import MemoryReader from './MemoryReader.vue'
import { category, isIndex } from '../../lib/vault'
import MemorySafety from './MemorySafety.vue'
const editing = ref<Note>()
type Mode = 'normal' | 'pinned' | 'excluded'
type Note = { mode: Mode; version: string; id: string; title: string; body: string; updated: string }
type Library = { notes: Note[]; enabled: boolean; last: string | null }
const library = ref<Library>({ notes: [], enabled: false, last: null })
const route = useRoute()
const tabs = ['Library', 'Processing', 'History', ...(screenControls ? ['Screen context' as const, 'Intelligent memory' as const] : [])] as const
const tab = ref<typeof tabs[number]>(screenControls && route.query.tab==='insights' ? 'Intelligent memory' : screenControls && route.query.tab==='screens' ? 'Screen context' : route.query.tab === 'processing' ? 'Processing' : 'Library')
const folder = ref('')
const index = computed(() => library.value.notes.find(isIndex))
const categories = computed(() => [...new Set(library.value.notes.map(category))].sort())
const previous = ref<string[]>([])
function jump(id: string, remember = true) {
  if (remember && note.value && id !== note.value.id) previous.value.push(note.value.id)
  query.value = ''
  folder.value = ''
  selected.value = id
}
const query = ref(''),
  selected = ref(String(route.query.id ?? '')),
  error = ref(''),
  busy = ref(false)
const draft = ref({ title: '', body: '' })
const source = (id: string) =>
  id.startsWith('md-') ? 'Markdown' : id.startsWith('auto-') ? 'Activity' : 'Personal'
const results = computed(() =>
  library.value.notes.filter((n) => (!folder.value || category(n) === folder.value) &&
    [n.title, n.body, source(n.id)].join(' ').toLowerCase().includes(query.value.trim().toLowerCase()),
  ),
)
const missingReference = computed(() => !!route.query.id && selected.value === route.query.id &&
  !library.value.notes.some(n => n.id === selected.value))
const note = computed(() => results.value.find((n) => n.id === selected.value) ??
  (missingReference.value ? undefined : results.value[0]))
async function setMode(n: Note, mode: Mode) {
  busy.value = true
  try {
    await handle(await fetch('/api/memory/' + n.id + '/recall?mode=' + mode, { method: 'PUT' }))
    n.mode = mode
    error.value = ''
  } catch (err) {
    error.value = String(err)
  } finally {
    busy.value = false
  }
}
async function openObsidian() {
  const n = note.value
  const key = n?.id.startsWith('md-') && n.title.startsWith('brain/') ? n.id : ''
  try {
    await handle(await fetch('/api/desktop/obsidian?note_id=' + encodeURIComponent(key), { method: 'POST' }))
    error.value = ''
  } catch (e) { error.value = String(e) }
}
async function openFolder(id = '') {
  error.value = ''
  try {
    await handle(await fetch('/api/desktop/memory-folder?note_id=' + encodeURIComponent(id), {
      method: 'POST',
    }))
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Could not open the memory folder.'
  }
}
async function load(enabled?: boolean) {
  busy.value = true
  try {
    const first = !library.value.notes.length
    library.value = await handle<Library>(
      await fetch('/api/memory' + (enabled === undefined ? '' : '/sync?enabled=' + enabled), {
        method: enabled === undefined ? 'GET' : 'POST',
      }),
    )
    if (first && !selected.value && index.value) selected.value = index.value.id
    if (!categories.value.includes(folder.value)) folder.value = ''
    previous.value = previous.value.filter(id => library.value.notes.some(n => n.id === id))
    error.value = ''
  } catch (e) {
    error.value = String(e)
  } finally {
    busy.value = false
  }
}
useWorkspace(() => load())
function start(n?: Note) {
  editing.value = n
  draft.value = { title: n?.title ?? '', body: n?.body ?? '' }
}
async function change(n?: Note, remove = false) {
  if (editing.value?.id !== n?.id) throw new Error('Selection changed. Reopen the note.')
  await handle(
    await fetch('/api/memory' + (n ? '/' + n.id + '?version=' + editing.value?.version : ''), {
      method: remove ? 'DELETE' : n ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: remove ? undefined : JSON.stringify(draft.value),
    }),
  )
  if (!n) {
    query.value = ''
    folder.value = ''
    selected.value = ''
  }
}
</script>
<template>
  <section class="planner page-grid" data-item-group>
    <div class="flex gap-2 flex-wrap">
      <button v-for="t in tabs" :key="t" class="act" :class="{primary:tab===t}" :aria-pressed="tab===t"
        @click="tab=t">{{ t }}</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="tab === 'Library'">
    <div class="panel">
      <div class="flex gap-2 flex-wrap items-center" v-actions>
        <h2 class="grow">Knowledge base · {{ library.notes.length }}</h2>
        <button v-if="desktop" class="act primary" title="Open this vault note or the shared index" @click="openObsidian">Open in Obsidian</button>
        <button v-if="desktop" class="act inline-flex gap-2 items-center" title="Open the brain folder for Markdown notes" @click="openFolder()">
          <Icon name="projects" :size="15" /> Open memory folder
        </button>
        <button class="act" :disabled="busy" @click="load()">Refresh</button>
        <ItemMenu v-for="item in [undefined, ...(note ? [note] : [])]"
          :key="item?.id || 'new'" label="Memory" :inline="!item">
          <ActionForm
            :label="item ? 'Edit memory' : 'New memory'"
            @open="start(item)"
            :action="() => change(item)"
            @saved="load()"
          >
            <label
              >Title<input
                required
                maxlength="300"
                v-model.trim="draft.title"
                :readonly="item?.id.startsWith('md-')"
            /></label>
            <label>Content<textarea required rows="10" maxlength="200000" v-model="draft.body" /></label>
          </ActionForm>
          <button v-if="desktop && item" class="act" @click="openFolder(item.id)">
            Open containing folder
          </button>
          <ActionForm
            v-if="item"
            remove
            label="Delete memory"
            @open="start(item)"
            :action="() => change(item, true)"
            @saved="load()"
          >
            Delete {{ item.title }}? This removes the note from recall. Prior versions stay in revision history until cleared. Logs, chats and backups remain.
          </ActionForm>
        </ItemMenu>
      </div>
      <p>
        <span v-if="desktop">Personal and activity notes are stored together in memory.db.</span>
        Chat can send relevant notes and context to your configured model. Keep sensitive details out of
        memory.
      </p>
    </div>
    <p v-if="missingReference && !busy" role="status">
      This reference is no longer available.
    </p>
    <div class="grid md:grid-cols-[minmax(230px,1fr)_minmax(0,2fr)] gap-3 items-start">
      <div class="panel min-w-0">
        <div class="flex gap-2 flex-wrap mb-3">
          <button class="act" v-if="index" @click="jump(index.id)">Memory index</button>
          <button class="act" v-if="previous.length" @click="jump(previous.pop()!,false)">Back</button>
        </div>
        <select v-model="folder" class="mb-2 w-full" aria-label="Memory category">
          <option value="">All categories</option>
          <option v-for="c in categories" :key="c" :value="c">{{ c }}</option>
        </select>
        <input
          type="search"
          placeholder="Search memories"
          aria-label="Search memories"
          v-model="query"
        />
        <div class="overflow-y-auto max-h-[26vh] md:max-h-[52vh] mt-3">
          <button
            v-for="n in results"
            :key="n.id"
            class="text-left w-full p-3 border-b border-white/10 hover:underline"
            :class="note?.id === n.id ? 'bg-accent text-black' : ''"
            v-actions="() => selected = n.id" @click="selected = n.id"
          >
            <small class="block uppercase tracking-widest opacity-70">{{ source(n.id) }}{{ n.mode === 'normal' ? '' : ' · ' + n.mode }}</small
            >{{ n.title }}
          </button>
          <p v-if="!results.length">No matching memories.</p>
        </div>
      </div>
      <article v-actions="() => {}" v-if="note" class="panel min-w-0">
        <h2>{{ source(note.id) }} · {{ new Date(note.updated).toLocaleString() }}</h2>
        <h3 class="sora text-xl mb-4">{{ note.title }}</h3>
        <div class="flex flex-wrap gap-2 mb-3">
          <button class="act" :disabled="busy" :aria-pressed="note.mode === 'pinned'"
            @click="setMode(note, note.mode === 'pinned' ? 'normal' : 'pinned')">
            {{ note.mode === 'pinned' ? 'Unpin' : 'Pin for chat' }}
          </button>
          <button class="act" :disabled="busy" :aria-pressed="note.mode === 'excluded'"
            @click="setMode(note, note.mode === 'excluded' ? 'normal' : 'excluded')">
            {{ note.mode === 'excluded' ? 'Allow in chat' : 'Exclude from chat' }}
          </button>
        </div>
        <p class="text-sm mb-3">{{ note.mode === 'excluded' ? 'Hidden from future memory lookups and chat note tools. Previous chats are unchanged.'
          : note.mode === 'pinned' ? 'Included in every chat request. You can pin two notes.'
          : 'Matched by relevance. Pin to include in every chat request.' }}</p>
        <MemoryReader :note="note" :notes="library.notes" @select="jump" />
      </article>
    </div>
    </template>
    <div v-if="tab === 'Processing'" class="panel">
      <h2>Local activity summaries · {{ library.enabled ? 'On' : 'Off' }}</h2>
      <p>
        Process productivity activity every minute. With local thought extraction enabled, chat turns
        go to the local model instead of being copied into new excerpts. Pausing keeps saved memories.
      </p>
      <div class="flex flex-wrap gap-2 items-center mt-3">
        <button class="act" :disabled="busy" @click="load(!library.enabled)">
          {{ library.enabled ? 'Pause summaries' : 'Enable summaries' }}
        </button>
        <button v-if="library.enabled" class="act" :disabled="busy" @click="load(true)">Sync now</button>
        <small v-if="library.last">Last sync {{ new Date(library.last).toLocaleString() }}</small>
      </div>
    </div>
    <div class="panel" v-if="tab === 'Processing'">
      <h2>Local chat insights</h2>
      <p>Qwen3 4B runs through Ollama on this computer. It groups existing and new chats into decisions,
        preferences, ideas and next actions in the shared Thoughts folder. Generated notes are excluded from chat recall by default.</p>
      <RouterLink class="underline text-accent" to="/dashboard/jobs">Manage in Jobs</RouterLink>
    </div>
    <ActivityMemory v-if="tab === 'Intelligent memory'" />
    <ScreenContext v-else-if="tab === 'Screen context'" />
    <MemorySafety v-else-if="tab !== 'Library'" :history="tab === 'History'" :notes="library.notes" @changed="load()" />
  </section>
</template>
