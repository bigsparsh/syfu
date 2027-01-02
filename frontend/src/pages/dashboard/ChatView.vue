<template>
  <div class="chat-grid collection min-w-0 relative">
    <div class="chat-column min-w-0 min-h-0">
      <!-- thread header -->
      <div class="relative min-h-12 flex flex-wrap items-center gap-2 px-2 sm:px-4 border-b border-white/15 shrink-0">
        <Icon name="chat" :size="16" class="text-white" />
        <h2 class="text-[11px] font-semibold text-white">Assistant</h2>
        <span
          v-if="promptId"
          class="hidden sm:inline text-[9px] uppercase tracking-wider text-zinc-500 tabular-nums"
          :title="promptId"
        >
          thread {{ promptId.slice(0, 8) }}
        </span>

        <div class="ml-auto flex items-center gap-3">
          <button v-if="screenControls" class="act" @click="privateOpen=true;privateChat?.showModal()">Ask memory</button>
          <button
            class="text-xs text-zinc-200 border border-white/20 px-2 py-1"
            :aria-expanded="toolsOpen"
            @click="toolsOpen = !toolsOpen"
          >
            Tools {{ calls.length }}
          </button>
          <button
            class="text-[10px] uppercase tracking-wider text-zinc-500 hover:text-white transition-colors disabled:opacity-40"
            :disabled="sending"
            @click="newThread"
          >
            new
          </button>
          <button
            class="flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-zinc-400 hover:text-white transition-colors"
            @click="menuOpen = !menuOpen"
          >
            chats
            <span class="px-1 py-0.5 bg-white/10 text-[9px] tabular-nums leading-none">
              {{ threads.length }}
            </span>
          </button>
          <span
            class="hidden sm:flex items-center gap-1.5 text-[9px] uppercase tracking-wider text-zinc-500"
          >
            <span class="w-1.5 h-1.5 rounded-full bg-white inline-block"></span> {{ sending ? 'Working' : 'Ready' }}
          </span>
        </div>

        <!-- click-away backdrop -->
        <div v-if="menuOpen" class="fixed inset-0 z-10" @click="menuOpen = false"></div>

        <!-- saved chats menu -->
        <div
          v-if="menuOpen"
          class="absolute rounded-xl right-3 top-full z-20 w-80 max-w-[calc(100vw-1.5rem)] max-h-[65vh] overflow-y-auto border border-white/20 bg-black shadow-2xl"
        >
          <div class="flex items-center justify-between px-3 py-2.5 border-b border-white/15">
            <span class="text-[10px] font-bold uppercase tracking-[0.18em] text-white">Saved chats</span>
            <button
              class="text-[9px] uppercase tracking-wider text-zinc-500 hover:text-white transition-colors disabled:opacity-40"
              :disabled="sending"
              @click="newThread"
            >
              + new
            </button>
          </div>

          <div class="divide-y divide-white/10">
            <div v-for="t in sortedThreads" v-actions :key="t.id" class="flex items-stretch">
              <button
                class="flex-1 min-w-0 px-3 py-2.5 text-left border-l-2 transition-colors disabled:opacity-50"
                :class="
                  t.id === activeId ? 'bg-white/10 border-white' : 'border-transparent hover:bg-white/5'
                "
                :disabled="sending"
                @click="selectThread(t.id)"
              >
                <span class="flex items-baseline gap-2">
                  <span class="truncate text-[11px] font-semibold text-white">{{ t.title }}</span>
                  <span class="ml-auto shrink-0 text-[9px] text-zinc-500 tabular-nums">{{
                    when(t.updatedAt)
                  }}</span>
                </span>
                <span class="mt-0.5 block truncate text-[10px] text-zinc-500">{{ preview(t) }}</span>
              </button>
              <ItemMenu label="Chat">
                <button class="danger" :disabled="sending" @click="removeThread(t.id)">Delete chat</button>
              </ItemMenu>
            </div>
          </div>
        </div>
      </div>

      <!-- thread -->
      <div ref="scroller" role="log" aria-label="Conversation" tabindex="0" @scroll="trackScroll" class="chat-log overflow-y-auto px-4 py-4 flex flex-col gap-3 min-h-0">
        <div
          v-for="m in messages" v-actions
          :key="m.id"
          data-enter
          class="rounded-xl max-w-[85%] sm:max-w-[75%] px-3.5 py-2 text-[13px] leading-relaxed break-words"
          :class="[
            m.from === 'me'
              ? 'bg-accent text-black self-end'
              : 'bg-neutral-900 border border-white/15 text-zinc-200 self-start',
            !m.text && sending ? 'hidden' : '',
          ]"
        >
          <div class="flex gap-2 items-start"><div class="min-w-0 flex-1"><MarkdownBody :content="m.text" />
          <details v-if="m.sources?.length" class="mt-2 text-xs">
            <summary class="cursor-pointer text-accent">Memory references ({{ m.sources.length }})</summary>
            <RouterLink v-for="item in m.sources" :key="item.id" :to="item.url"
              class="block mt-2 underline">
              {{ item.title }} · {{ item.reason }} · {{ new Date(item.updated).toLocaleString() }}
            </RouterLink>
          </details>
          <ChatQuestions
            v-for="call in m.calls?.filter(c => c.questionState && m.id === messages[messages.length - 1]?.id)"
            :key="call.id" :call="call" :disabled="sending"
            @answer="send($event)"
          />
          <ChatReview
            v-for="call in m.calls?.filter(c => c.name === 'propose_action' && c.phase === 'done')"
            :key="call.id"
            :call="call"
          />
          </div>
          <div class="planner flex items-center gap-2" v-if="m.text && m.text !== GREETING && !sending">
            <ItemMenu label="Message">
              <button @click="copyMessage(m)">Copy message</button>
              <ActionForm v-if="m.from === 'ai'"
              label="Save to project"
              @open="prepareResearch"
              :action="() => saveResearch(m.text)"
              @saved="savedId = m.id"
              >
              <label
                >Project<select aria-label="Project" required v-model="project">
                  <option value="">Choose a project</option>
                  <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.title }}</option>
                </select></label
              >
              <label
                >Research title<input required maxlength="100" v-model.trim="researchTitle"
              /></label>
              <p>{{ projectStatus }}</p>
              </ActionForm>
            </ItemMenu>
          </div>
          </div>
          <div v-if="copied === m.id || savedId === m.id">
            <span role="status" v-if="copied === m.id">Copied</span>
            <span v-if="savedId === m.id" role="status"> Saved to project</span>
          </div>
        </div>

        <!-- transient tool / thinking status -->
        <div
          v-if="sending && status"
          class="rounded-xl max-w-[85%] sm:max-w-[75%] px-3.5 py-2 text-[12px] leading-relaxed bg-neutral-900 border border-white/15 text-zinc-400 self-start"
        >
          <span class="inline-flex items-center gap-2">
            <span class="w-1.5 h-1.5 rounded-full bg-white inline-block animate-pulse"></span>
            {{ status }}
          </span>
        </div>

        <div
          v-if="error"
          class="rounded-xl max-w-[85%] sm:max-w-[75%] px-3.5 py-2 text-[12px] leading-relaxed border border-red-500/40 text-red-300 self-start"
        >
          {{ error }}
        </div>
      </div>

      <!-- composer -->
      <div class="chat-composer border-t border-white/15 shrink-0">
        <!-- markdown toolbar -->
        <div class="flex flex-wrap items-center gap-1 px-3 pt-2">
          <span class="mr-1 text-xs font-medium text-zinc-500"
            >Markdown</span
          >
          <button
            v-for="action in mdActions"
            :key="action.label"
            type="button"
            :title="action.title"
            class="h-6 min-w-6 px-1.5 border border-white/10 text-[10px] text-zinc-400 hover:border-white/30 hover:text-white transition-colors disabled:opacity-30"
            :class="action.class"
            :disabled="sending"
            @click="action.run"
          >
            {{ action.label }}
          </button>
          <button
            type="button"
            class="ml-1 h-6 px-2 border text-[9px] font-bold uppercase tracking-wider transition-colors disabled:opacity-30"
            :class="
              previewing
                ? 'border-accent bg-accent text-black'
                : 'border-white/10 text-zinc-400 hover:border-white/30 hover:text-white'
            "
            :disabled="sending"
            @click="togglePreview"
          >
            {{ previewing ? 'Edit' : 'Preview' }}
          </button>
          <span class="ml-auto hidden sm:inline text-[9px] uppercase tracking-wider text-zinc-500">
            Enter to send · Shift+Enter for a new line
          </span>
        </div>

        <div class="flex items-end gap-2 px-3 pb-3 pt-2">
          <!-- rendered markdown preview -->
          <div
            v-if="previewing"
            class="flex-1 min-w-0 min-h-[104px] max-h-[240px] overflow-y-auto px-3.5 py-3 border border-white/15 bg-neutral-950 text-[14px] text-zinc-200"
          >
            <MarkdownBody v-if="draft.trim()" :content="draft" />
            <p v-else class="text-zinc-500">Nothing to preview yet — switch to Edit and start typing.</p>
          </div>

          <!-- editor -->
          <textarea
            v-else
            ref="inputEl"
            v-model="draft"
            :disabled="sending"
            rows="3"
            placeholder="Ask SYFU to plan your day… Markdown works here: **bold**, `code`, - lists"
            class="flex-1 min-w-0 min-h-[104px] max-h-[240px] px-3.5 py-3 bg-transparent border border-white/15 text-white text-[14px] leading-relaxed placeholder:text-zinc-500 outline-none focus:border-white/40 disabled:opacity-60 resize-none overflow-y-auto"
            @keydown="onComposerKeydown"
            @input="autosize"
          ></textarea>

          <button
            class="h-11 shrink-0 px-5 text-[11px] font-bold uppercase tracking-wider bg-accent text-black transition-opacity disabled:opacity-40 disabled:cursor-not-allowed"
            :disabled="sending || !draft.trim()"
            @click="send()"
          >
            {{ sending ? '…' : 'Send' }}
          </button>
        </div>
      </div>
    </div>
    <aside
      v-if="toolsOpen"
      aria-label="Tool activity"
      class="absolute inset-0 z-10 xl:static min-h-0 flex flex-col bg-neutral-950 border border-white/15 min-w-0"
    >
      <header class="h-12 px-4 border-b border-white/15 flex items-center gap-2 shrink-0">
        <h3 class="font-semibold text-sm">Tool activity</h3>
        <span class="text-zinc-400 text-xs">{{ calls.length }}</span>
        <button class="ml-auto p-2" aria-label="Close tool activity" @click="toolsOpen = false">
          <Icon name="x" :size="15" />
        </button>
      </header>
      <div class="overflow-auto min-h-0 grow p-3 space-y-3">
        <p v-if="!calls.length" class="text-sm text-zinc-400 p-2">
          When the assistant uses a tool, its inputs and results appear here.
        </p>
        <details
          v-for="(call, i) in calls"
          :key="call.key"
          :open="i === 0"
          class="border border-white/15 text-xs bg-black"
        >
          <summary class="cursor-pointer p-3 break-all">
            <span class="font-mono">{{ call.name }}</span>
            <span
              class="block mt-1 ml-4"
              :class="
                call.phase === 'failed'
                  ? 'text-red-300'
                  : call.phase === 'running'
                    ? 'text-blue-400 animate-pulse'
                    : 'text-emerald-300'
              "
              >{{
                call.phase === 'done' ? 'Completed' : call.phase === 'failed' ? 'Failed' : 'Running…'
              }}</span
            >
          </summary>
          <div class="border-t border-white/10 p-3">
            <p class="truncate text-zinc-400 mb-3" :title="call.question">{{ call.question }}</p>
            <h4 class="uppercase tracking-widest text-zinc-400">Input</h4>
            <pre class="my-2 whitespace-pre-wrap break-all">{{ pretty(call.input) }}</pre>
            <h4 class="uppercase tracking-widest text-zinc-400 mt-4">Result</h4>
            <pre class="mt-2 whitespace-pre-wrap break-all">{{
              pretty(call.result) || (call.phase === 'running' ? 'Waiting…' : 'No output')
            }}</pre>
            <p class="mt-2 text-amber-300" v-if="call.truncated">Output shortened for display.</p>
          </div>
        </details>
      </div>
    </aside>
  <dialog v-if="screenControls" ref="privateChat" class="planner private-memory" aria-label="Ask local memory" @close="privateOpen=false">
    <header class="flex justify-between items-center mb-3"><strong>Private memory assistant</strong>
      <button class="act" @click="privateChat?.close()">Close</button></header>
    <ActivityMemory v-if="privateOpen" @navigate="privateChat?.close()" />
  </dialog>
  </div>
</template>

<script setup lang="ts">
import ActivityMemory from './ActivityMemory.vue'
import { screenControls } from '../../lib/desktop'
const privateChat=ref<HTMLDialogElement>()
const privateOpen=ref(false)
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { computed, nextTick, onBeforeUnmount, onActivated, onDeactivated, ref, watch } from 'vue'
import Icon from '../../components/Icon.vue'
import ActionForm from './ActionForm.vue'
import { automation } from '../../lib/automation'
import { listProjects, type Project } from '../../lib/projectsApi'
const projects = ref<Project[]>([])
const project = ref(''),
  researchTitle = ref(''),
  projectStatus = ref('')
const savedId = ref<number | string>()
async function prepareResearch() {
  project.value = ''
  researchTitle.value = ''
  projectStatus.value = 'Loading…'
  projects.value = []
  try {
    projects.value = await listProjects()
    projectStatus.value = projects.value.length
      ? 'The full reply will be saved.'
      : 'Create a project first.'
  } catch (e) {
    projectStatus.value = String(e)
  }
}
function saveResearch(body: string) {
  return automation('research', 'POST', { project_id: project.value, title: researchTitle.value, body })
}
import MarkdownBody from '../../components/MarkdownBody.vue'
import { invalidate } from '../../lib/workspace'
import ChatQuestions from './ChatQuestions.vue'
import ChatReview from './ChatReview.vue'
import { streamChat, type ToolEvent, type MemorySource } from '../../lib/chatApi'

const emit = defineEmits<{ unread: [value: boolean] }>()
const wideScreen = matchMedia('(min-width: 80rem)')
const toolsOpen = ref(wideScreen.matches)
function closeOverlay() {
  if (!wideScreen.matches) toolsOpen.value = false
}
wideScreen.addEventListener('change', closeOverlay)
onBeforeUnmount(() => wideScreen.removeEventListener('change', closeOverlay))
let visible = false
function pretty(value?: string) {
  if (!value) return ''
  try {
    return JSON.stringify(JSON.parse(value), null, 2)
  } catch {
    return value
  }
}
interface Message {
  sources?: MemorySource[]
  calls?: ToolEvent[]
  id: number
  from: 'me' | 'ai'
  text: string
}

interface ChatThread {
  id: string
  promptId: string | null
  title: string
  messages: Message[]
  updatedAt: number
}

const GREETING = 'Hi — I can plan your tasks, projects and timetable. What are we working on?'
const STORAGE_KEY = 'syfu.chat.threads.v1'
const ACTIVE_KEY = 'syfu.chat.active.v1'
const TITLE_LIMIT = 64

let nextId = 0
let persistTimer: ReturnType<typeof setTimeout> | undefined

function uid(): string {
  try {
    if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  } catch {
    /* fall through */
  }
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function makeThread(): ChatThread {
  return {
    id: uid(),
    promptId: null,
    title: 'New chat',
    messages: [{ id: nextId++, from: 'ai', text: GREETING }],
    updatedAt: Date.now(),
  }
}

function isMessage(value: unknown): value is Message {
  if (!value || typeof value !== 'object') return false
  const message = value as Record<string, unknown>
  return typeof message.text === 'string' && (message.from === 'me' || message.from === 'ai')
}

function isThread(value: unknown): value is ChatThread {
  if (!value || typeof value !== 'object') return false
  const thread = value as Record<string, unknown>
  return (
    typeof thread.id === 'string' && Array.isArray(thread.messages) && thread.messages.every(isMessage)
  )
}

function loadSaved(): { threads: ChatThread[]; activeId: string | null } {
  if (typeof localStorage === 'undefined') return { threads: [], activeId: null }

  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    const parsed: unknown = raw ? JSON.parse(raw) : []
    const threads = Array.isArray(parsed) ? parsed.filter(isThread) : []

    for (const thread of threads) {
      if (!thread.id.trim()) thread.id = uid()
      if (typeof thread.promptId !== 'string') thread.promptId = null
      if (!thread.title || !thread.title.trim()) thread.title = 'Saved chat'
      if (!Number.isFinite(thread.updatedAt)) thread.updatedAt = Date.now()
      if (!thread.messages.length) {
        thread.messages = [{ id: nextId++, from: 'ai', text: GREETING }]
      }
    }

    const storedActive = localStorage.getItem(ACTIVE_KEY)
    const activeId = threads.find((thread) => thread.id === storedActive)?.id ?? threads[0]?.id ?? null

    return { threads, activeId }
  } catch {
    return { threads: [], activeId: null }
  }
}

const saved = loadSaved()
const threads = ref<ChatThread[]>(saved.threads)
const activeId = ref<string | null>(saved.activeId)

if (!threads.value.length) {
  const thread = makeThread()
  threads.value.push(thread)
  activeId.value = thread.id
}

nextId =
  Math.max(0, ...threads.value.flatMap((thread) => thread.messages.map((message) => message.id))) + 1

const activeThread = computed(() => threads.value.find((thread) => thread.id === activeId.value) ?? null)
const messages = computed(() => activeThread.value?.messages ?? [])
const calls = computed(() =>
  messages.value
    .flatMap((m, i) =>
      (m.calls ?? []).map((c, index) => ({
        ...c,
        key: m.id + '-' + index,
        question: messages.value[i - 1]?.text,
      })),
    )
    .reverse(),
)
const promptId = computed(() => activeThread.value?.promptId ?? null)
const sortedThreads = computed(() => [...threads.value].sort((a, b) => b.updatedAt - a.updatedAt))

import { chatContext } from '../../lib/google'
const copied = ref<number>()
async function copyMessage(m: { id: number; text: string }) {
  try {
    await navigator.clipboard.writeText(m.text)
    copied.value = m.id
    setTimeout(() => { if (copied.value === m.id) copied.value = undefined }, 1800)
  } catch {
    error.value = 'Clipboard unavailable. Select the text and copy it manually.'
  }
}
const draft = ref('')
const sending = ref(false)
const status = ref('')
const error = ref('')
const menuOpen = ref(false)
const previewing = ref(false)
const scroller = ref<HTMLElement | null>(null)
const inputEl = ref<HTMLTextAreaElement | null>(null)

const MIN_COMPOSER_H = 104
const MAX_COMPOSER_H = 240

function autosize() {
  const el = inputEl.value
  if (!el) return
  el.style.height = 'auto'
  const next = Math.min(Math.max(el.scrollHeight, MIN_COMPOSER_H), MAX_COMPOSER_H)
  el.style.height = `${next}px`
}

function replaceSelection(before: string, after = before, placeholder = 'text') {
  const el = inputEl.value
  const value = draft.value

  if (!el) {
    draft.value = `${value}${before}${placeholder}${after}`
    return
  }

  const start = el.selectionStart ?? value.length
  const end = el.selectionEnd ?? start
  const selected = value.slice(start, end) || placeholder

  draft.value = `${value.slice(0, start)}${before}${selected}${after}${value.slice(end)}`

  nextTick(() => {
    el.focus()
    el.setSelectionRange(start + before.length, start + before.length + selected.length)
    autosize()
  })
}

function prefixLines(prefix: string, placeholder = 'item') {
  const el = inputEl.value
  const value = draft.value

  if (!el) {
    draft.value = `${value}${prefix}${placeholder}`
    return
  }

  const start = el.selectionStart ?? value.length
  const end = el.selectionEnd ?? start
  const lineStart = value.lastIndexOf('\n', Math.max(0, start - 1)) + 1
  let lineEnd = value.indexOf('\n', end)
  if (lineEnd === -1) lineEnd = value.length

  const block = value.slice(lineStart, lineEnd) || placeholder
  const updated = block
    .split('\n')
    .map((line) => (line.trim() ? `${prefix}${line}` : line))
    .join('\n')

  draft.value = `${value.slice(0, lineStart)}${updated}${value.slice(lineEnd)}`

  nextTick(() => {
    el.focus()
    el.setSelectionRange(lineStart + prefix.length, lineStart + updated.length)
    autosize()
  })
}

const mdActions = [
  {
    label: 'B',
    title: 'Bold',
    class: 'font-bold',
    run: () => replaceSelection('**', '**', 'bold text'),
  },
  { label: 'I', title: 'Italic', class: 'italic', run: () => replaceSelection('_', '_', 'italic text') },
  {
    label: '</>',
    title: 'Inline code',
    class: 'font-mono',
    run: () => replaceSelection('`', '`', 'code'),
  },
  { label: 'H2', title: 'Heading', class: 'font-bold', run: () => prefixLines('## ', 'Heading') },
  { label: '•', title: 'Bullet list', class: '', run: () => prefixLines('- ', 'item') },
  { label: '1.', title: 'Numbered list', class: '', run: () => prefixLines('1. ', 'item') },
  { label: '❝', title: 'Quote', class: '', run: () => prefixLines('> ', 'quote') },
  {
    label: 'Link',
    title: 'Link',
    class: '',
    run: () => replaceSelection('[', '](https://)', 'link text'),
  },
]

function togglePreview() {
  previewing.value = !previewing.value
  if (!previewing.value) {
    nextTick(() => {
      focusInput()
      autosize()
    })
  }
}

function onComposerKeydown(event: KeyboardEvent) {
  if (event.key !== 'Enter') return
  if (event.isComposing || event.keyCode === 229) return

  // Shift+Enter keeps the native newline behaviour.
  if (event.shiftKey) return

  event.preventDefault()
  void send()
}

let followReply = true
function trackScroll() {
  const el = scroller.value
  if (el && visible) followReply = el.scrollHeight - el.clientHeight - el.scrollTop < 36
}

function scrollToBottom() {
  followReply = true
  const el = scroller.value
  if (el) el.scrollTop = el.scrollHeight
}

function focusInput() {
  if (visible) inputEl.value?.focus({ preventScroll: true })
}

function persistNow() {
  try {
    const data = JSON.stringify(threads.value)
    // Preserve the conversation even if cached results grow beyond browser quota.
    try {
      localStorage.setItem(STORAGE_KEY, data)
    } catch {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify(threads.value, (k, v) => (k === 'calls' ? undefined : v)),
      )
    }
    if (activeId.value) localStorage.setItem(ACTIVE_KEY, activeId.value)
  } catch {
    /* storage unavailable or full */
  }
}

function schedulePersist() {
  if (persistTimer) clearTimeout(persistTimer)
  persistTimer = setTimeout(persistNow, 350)
}

watch(threads, schedulePersist, { deep: true })
watch(activeId, schedulePersist)
watch(draft, () => nextTick(autosize))

onBeforeUnmount(() => {
  if (persistTimer) clearTimeout(persistTimer)
  persistNow()
})

function newThread() {
  if (sending.value) return

  const thread = makeThread()
  threads.value.unshift(thread)
  activeId.value = thread.id
  menuOpen.value = false
  draft.value = ''
  previewing.value = false
  status.value = ''
  error.value = ''

  persistNow()
  nextTick(() => {
    scrollToBottom()
    focusInput()
    autosize()
  })
}

function selectThread(id: string) {
  if (sending.value || id === activeId.value) {
    menuOpen.value = false
    return
  }

  activeId.value = id
  menuOpen.value = false
  draft.value = ''
  previewing.value = false
  status.value = ''
  error.value = ''

  persistNow()
  nextTick(() => {
    scrollToBottom()
    focusInput()
    autosize()
  })
}

async function removeThread(id: string) {
  if (sending.value) return

  const pid = threads.value.find((t) => t.id === id)?.promptId
  if (
    !window.confirm(
      'Delete this chat and its saved conversation? Separate memories and logs will remain.',
    )
  )
    return
  if (pid) {
    try {
      const response = await fetch('/api/chat/' + encodeURIComponent(pid), { method: 'DELETE' })
      if (!response.ok) throw Error()
    } catch {
      error.value = 'Could not delete the saved conversation. Please retry.'
      return
    }
  }
  threads.value = threads.value.filter((thread) => thread.id !== id)

  if (activeId.value === id) {
    const next = sortedThreads.value[0]
    if (next) {
      activeId.value = next.id
    } else {
      const thread = makeThread()
      threads.value.push(thread)
      activeId.value = thread.id
    }
  }

  persistNow()
  nextTick(() => {
    scrollToBottom()
    focusInput()
    autosize()
  })
}

function preview(thread: ChatThread): string {
  const last = thread.messages[thread.messages.length - 1]
  if (!last?.text.trim()) return 'No messages yet'
  return last.text.replace(/\s+/g, ' ').trim().slice(0, 90)
}

function when(timestamp: number): string {
  const date = new Date(timestamp)
  if (Number.isNaN(date.getTime())) return ''

  const today = new Date()
  if (date.toDateString() === today.toDateString()) {
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  }
  return date.toLocaleDateString([], { month: 'short', day: 'numeric' })
}

async function send(answer?: string) {
  const text = answer ?? draft.value.trim()
  const thread = activeThread.value
  if (!text || sending.value || !thread) return

  if (thread.title === 'New chat') {
    thread.title = text.replace(/\s+/g, ' ').slice(0, TITLE_LIMIT)
  }
  thread.updatedAt = Date.now()

  if (answer === undefined) draft.value = ''
  error.value = ''
  status.value = 'Thinking'
  sending.value = true
  menuOpen.value = false

  thread.messages.push({ id: nextId++, from: 'me', text })
  thread.messages.push({ id: nextId++, from: 'ai', text: '' })
  const reply = thread.messages[thread.messages.length - 1]

  await nextTick()
  scrollToBottom()

  let streamError = ''

  try {
    await streamChat(text, thread.promptId, {
      onMeta: (pid) => {
        thread.promptId = pid
      },
      onSources: (sources) => { reply.sources = sources },
      onTool: (event) => {
        if (event.name === 'read_gmail_attachment' && event.phase === 'done') {
          window.dispatchEvent(new Event('syfu:pdf-request'))
        }
        if (event.name === 'ask_user' && event.phase === 'done' && event.result) {
          const { questions } = JSON.parse(event.result)
          event.questionState = { index: 0, answers: questions.map(() => ({ choices: [], text: '' })) }
          if (!reply.text.trim()) reply.text = questions.length === 1 ? 'One question' : 'A few questions'
        }
        reply.calls ??= []
        const entries = reply.calls
        const existing = entries.find((c) => c.id === event.id && c.phase === 'running')
        if (existing) Object.assign(existing, event)
        else entries.push(event)
        status.value = event.phase === 'running' ? 'Running ' + event.name : 'Thinking'
      },
      onStatus: (toolName) => {
        status.value = 'Finished ' + toolName
      },
      onToken: (chunk) => {
        status.value = ''
        reply.text += chunk
        void nextTick(() => {
          if (visible && followReply) scrollToBottom()
        })
      },
      onDone: (pid) => {
        thread.promptId = pid
      },
      onError: (detail) => {
        streamError = detail
      },
    })

    if (streamError) throw new Error(streamError)
    if (!reply.text.trim()) reply.text = 'Done.'
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
    if (reply.calls?.length && !reply.text.trim()) reply.text = error.value
    if (!reply.text.trim()) {
      thread.messages = thread.messages.filter((message) => message !== reply)
    }
  } finally {
    for (const call of reply.calls ?? []) {
      if (call.phase === 'running') {
        call.phase = 'failed'
        call.result = 'Stream interrupted.'
      }
    }
    if (!visible || document.hidden) emit('unread', true)
    invalidate()
    thread.updatedAt = Date.now()
    sending.value = false
    status.value = ''
    await nextTick()
    autosize()
    if (followReply) {
      scrollToBottom()
      focusInput()
    }
    persistNow()
  }
}

function acknowledge() {
  if (visible && !document.hidden) emit('unread', false)
}
onDeactivated(() => {
  privateChat.value?.close()
  visible = false
  menuOpen.value = false
})
document.addEventListener('visibilitychange', acknowledge)
onBeforeUnmount(() => document.removeEventListener('visibilitychange', acknowledge))
watch(chatContext, () => {
  if (visible && chatContext.value) {
    draft.value = [draft.value, chatContext.value].filter(Boolean).join('\n\n')
    chatContext.value = ''
    void nextTick(autosize)
  }
})
onActivated(() => {
  if (chatContext.value) {
    draft.value = [draft.value, chatContext.value].filter(Boolean).join('\n\n')
    chatContext.value = ''
  }
  visible = true
  acknowledge()
  nextTick(() => {
    scrollToBottom()
    focusInput()
    autosize()
  })
})
</script>

<style scoped>
.chat-grid { grid-template-rows: minmax(0, 1fr) }
.chat-column {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: auto minmax(0, 1fr) auto;
}
.chat-column > * { min-width: 0 }
.chat-log { overscroll-behavior: contain; overflow-anchor: none }
.chat-log > * { flex: none; min-width: 0 }
.chat-composer :is(textarea, .overflow-y-auto) {
  min-height: min(104px, 14dvh);
  max-height: min(240px, 25dvh);
}
@media (max-height: 600px) {
  .chat-composer > div:first-child {
    flex-wrap: nowrap;
    overflow-x: auto;
    white-space: nowrap;
  }
  .chat-composer > div:first-child > * { flex-shrink: 0 }
}
</style>

<style scoped>
dialog.private-memory{margin:auto;padding:20px;width:min(960px,94vw);max-height:90dvh;border-radius:var(--radius-panel);background:var(--surface);color:inherit;overflow:auto}
dialog.private-memory:not([open]){display:none}
dialog.private-memory::backdrop{background:#0009}
</style>
