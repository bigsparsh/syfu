<script setup lang="ts">
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { useRoute } from 'vue-router'
import { computed, ref } from 'vue'
import { handle } from '../../lib/pointsApi'
import { useWorkspace } from '../../lib/workspace'
import ActionForm from './ActionForm.vue'

type Note = { id: string; title: string; body: string; updated: string }
type Library = { notes: Note[]; enabled: boolean; last: string | null }
const library = ref<Library>({ notes: [], enabled: false, last: null })
const query = ref(''),
  selected = ref(String(useRoute().query.id ?? '')),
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
const note = computed(() => results.value.find((n) => n.id === selected.value) ?? results.value[0])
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
  draft.value = { title: n?.title ?? '', body: n?.body ?? '' }
}
async function change(n?: Note, remove = false) {
  await handle(
    await fetch('/api/memory' + (n ? '/' + n.id : ''), {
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
          <ActionForm
            v-if="item"
            remove
            label="Delete memory"
            :action="() => change(note, true)"
            @saved="load()"
          >
            Delete {{ note.title }}? This removes the note from recall. Original activity logs and chat
            history remain.
          </ActionForm>
        </ItemMenu>
      </div>
      <p>
        Chat can send relevant notes and context to your configured model. Keep sensitive details out of
        memory.
      </p>
    </div>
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
            <small class="block uppercase tracking-widest opacity-70">{{ source(n.id) }}</small
            >{{ n.title }}
          </button>
          <p v-if="!results.length">No matching memories.</p>
        </div>
      </div>
      <article v-actions="() => {}" v-if="note" class="panel min-w-0">
        <h2>{{ source(note.id) }} · {{ new Date(note.updated).toLocaleString() }}</h2>
        <h3 class="sora text-xl mb-4">{{ note.title }}</h3>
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
  </section>
</template>
