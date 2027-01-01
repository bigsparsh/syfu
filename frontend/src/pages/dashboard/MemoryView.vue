<script setup lang="ts">
import { desktop } from '../../lib/desktop'
import Icon from '../../components/Icon.vue'
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { useRoute } from 'vue-router'
import { computed, ref } from 'vue'
import { handle } from '../../lib/pointsApi'
import { useWorkspace } from '../../lib/workspace'
import ActionForm from './ActionForm.vue'

import MemorySafety from './MemorySafety.vue'
const editing = ref<Note>()
type Mode = 'normal' | 'pinned' | 'excluded'
type Note = { mode: Mode; version: string; id: string; title: string; body: string; updated: string }
type Library = { notes: Note[]; enabled: boolean; last: string | null }
const library = ref<Library>({ notes: [], enabled: false, last: null })
const route = useRoute()
const query = ref(''),
  selected = ref(String(route.query.id ?? '')),
  error = ref(''),
  busy = ref(false)
const draft = ref({ title: '', body: '' })
const source = (id: string) =>
  id.startsWith('md-') ? 'Markdown' : id.startsWith('auto-') ? 'Activity' : 'Personal'
const results = computed(() =>
  library.value.notes.filter((n) =>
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
    library.value = await handle<Library>(
      await fetch('/api/memory' + (enabled === undefined ? '' : '/sync?enabled=' + enabled), {
        method: enabled === undefined ? 'GET' : 'POST',
      }),
    )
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
    selected.value = ''
  }
}
</script>
<template>
  <section class="planner page-grid" data-item-group>
    <div class="panel">
      <div class="flex gap-2 flex-wrap items-center" v-actions>
        <h2 class="grow">Knowledge base · {{ library.notes.length }}</h2>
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
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="grid md:grid-cols-[minmax(230px,1fr)_2fr] gap-3">
      <div class="panel min-w-0">
        <input
          type="search"
          placeholder="Search memories"
          aria-label="Search memories"
          v-model="query"
        />
        <div class="overflow-y-auto max-h-[42vh] mt-3">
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
        <div class="whitespace-pre-wrap">{{ note.body || 'Empty document. Edit to add context.' }}</div>
      </article>
    </div>
    <div class="panel">
      <h2>Local activity summaries · {{ library.enabled ? 'On' : 'Off' }}</h2>
      <p>
        When enabled, SYFU reads existing and new chat and productivity logs every minute while the API
        runs. Pausing keeps saved memories.
      </p>
      <div class="flex flex-wrap gap-2 items-center mt-3">
        <button class="act" :disabled="busy" @click="load(!library.enabled)">
          {{ library.enabled ? 'Pause summaries' : 'Enable summaries' }}
        </button>
        <button v-if="library.enabled" class="act" :disabled="busy" @click="load(true)">Sync now</button>
        <small v-if="library.last">Last sync {{ new Date(library.last).toLocaleString() }}</small>
      </div>
    </div>
    <MemorySafety :notes="library.notes" @changed="load()" />
  </section>
</template>
