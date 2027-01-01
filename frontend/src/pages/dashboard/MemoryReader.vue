<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import MarkdownBody from '../../components/MarkdownBody.vue'
import { isIndex, label, vault, type VaultNote } from '../../lib/vault'

const props = defineProps<{ note: VaultNote; notes: VaultNote[] }>()
const emit = defineEmits<{ select: [id: string] }>()
const reader = ref<HTMLElement>()
const modes = ['Preview','Source','Graph'] as const
const mode = ref<typeof modes[number]>('Preview')
const message = ref('')
const links = computed(() => vault(props.notes))
const outgoing = computed(() => [...(links.value.outgoing.get(props.note.id) ?? [])])
const incoming = computed(() => [...(links.value.incoming.get(props.note.id) ?? [])])
const neighbors = computed(() => [...new Set([...outgoing.value, ...incoming.value])])
const nodes = computed(() => {
  const items = neighbors.value.slice(0,10)
  return items.map((note,i) => {
    const angle = Math.PI*2*i/items.length - Math.PI/2
    return { note, x: 300 + 202*Math.cos(angle), y: 175 + 134*Math.sin(angle) }
  })
})
watch(() => props.note.id, () => {
  message.value = ''
  if (mode.value === 'Source') mode.value = 'Preview'
})
async function follow(raw: string) {
  const target = links.value.resolve(props.note, raw)
  if (!target) {
    message.value = 'Missing or ambiguous link · ' + raw
    return
  }
  message.value = ''
  emit('select',target.id)
  await nextTick()
  const anchor = raw.split('#')[1]
  if (anchor) {
    let name = anchor
    try { name = decodeURIComponent(anchor) } catch { /* literal heading */ }
    const normalize = (s: string) => s.trim().toLowerCase().replace(/\s+/g,'-')
    const heading = Array.from(reader.value?.querySelectorAll('h1,h2,h3,h4,h5,h6') ?? [])
      .find(h => normalize(h.textContent ?? '') === normalize(name))
    if (heading) heading.scrollIntoView({block:'center'})
    else message.value = 'Heading unavailable · ' + name
  } else reader.value?.scrollIntoView({block:'nearest'})
}
</script>
<template>
  <div ref="reader" class="reader grid gap-4 min-w-0">
    <div class="flex gap-1 flex-wrap">
      <button v-for="m in modes" :key="m" class="act" :class="{primary:mode === m}"
        :aria-pressed="mode === m" @click="mode=m; message=''">{{ m }}</button>
    </div>
    <p v-if="message" role="status">{{ message }}</p>
    <pre v-if="mode === 'Source'" class="whitespace-pre-wrap text-sm">{{ note.body || 'Empty document' }}</pre>
    <template v-else-if="mode === 'Graph'">
      <svg v-if="nodes.length" viewBox="0 0 600 350" class="map w-full" aria-label="Local note graph">
        <line v-for="n in nodes" :key="n.note.id" x1="300" y1="175" :x2="n.x" :y2="n.y" />
        <circle cx="300" cy="175" r="12" class="center"/>
        <text x="300" y="209">{{ label(note).slice(0,22) }}</text>
        <g v-for="n in nodes" :key="n.note.id" :transform="'translate('+n.x+','+n.y+')'"
          tabindex="0" role="button" :aria-label="'Open '+n.note.title"
          @click="emit('select',n.note.id)" @keydown.enter="emit('select',n.note.id)"
          @keydown.space.prevent="emit('select',n.note.id)">
          <title>{{ n.note.title }}</title>
          <circle r="9"/><text y="25">{{ label(n.note).slice(0,16) }}</text>
        </g>
      </svg>
      <p v-else>No linked notes yet. Add a link such as <code>[[Reading list]]</code>.</p>
      <small v-if="neighbors.length > 10">Showing 10 of {{ neighbors.length }} connections. All links are listed below.</small>
    </template>
    <MarkdownBody v-else-if="note.body.trim()" vault :content="note.body" @follow="follow" />
    <p v-else-if="isIndex(note)">Your index is empty. Markdown and personal notes appear below automatically.
      Edit the index to organize them with <code>[[Note name|Display text]]</code> or Markdown links.</p>
    <p v-else>Empty document. Edit to add context.</p>
    <template v-if="mode !== 'Source'">
      <div v-for="section in [{name:'Links',items:outgoing},{name:'Backlinks',items:incoming}]" :key="section.name">
        <details v-if="section.items.length" :open="mode === 'Graph' || !note.body.trim()">
          <summary class="text-sm font-medium">{{ section.name }} ({{ section.items.length }})</summary>
          <button class="block text-left text-accent mt-2" v-for="n in section.items" :key="n.id"
            :title="n.title" @click="emit('select',n.id)">{{ label(n) }}</button>
        </details>
      </div>
    </template>
  </div>
</template>
<style scoped>
.reader { overflow-wrap:anywhere; grid-template-columns:minmax(0,1fr) }
.reader :deep(.md) { overflow-x:auto; line-height:1.75 }
.reader :deep(.md a) { color:var(--color-accent) }
.map { max-height:420px; border-radius:12px; background:radial-gradient(var(--divider) 1px,transparent 1px) 0 0 / 18px 18px }
.map line { stroke:currentColor; opacity:.3 }
.map circle { fill:currentColor }
.map g { cursor:pointer }
.map g:hover, .map g:focus, .center { color:var(--color-accent) }
.map text { fill:currentColor; font-size:14px; text-anchor:middle }
</style>
