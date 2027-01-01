<template>
  <div class="md" @click="follow" v-html="html"></div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import MarkdownIt from 'markdown-it'

import { wiki } from '../lib/vault'
const props = defineProps<{ content: string; vault?: boolean }>()
const emit = defineEmits<{ follow: [path: string] }>()
function follow(event: MouseEvent) {
  if (!props.vault) return
  const link = (event.target as Element)?.closest('a[data-note]')
  if (link) {
    event.preventDefault()
    emit('follow', link.getAttribute('data-note')!)
  }
}

const md = new MarkdownIt({
  html: false, // never render raw HTML coming from the model
  linkify: true,
  breaks: true,
})

if (props.vault) {
  md.use(wiki)
  // Keep a local reading session private. No automatic remote image requests.
  md.renderer.rules.image = (tokens, i) => md.utils.escapeHtml(tokens[i].content || 'Image')
}
const defaultLinkOpen =
  md.renderer.rules.link_open ??
  ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options))

md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  const href = String(tokens[idx].attrGet('href') ?? '')
  if (props.vault && (tokens[idx].markup === 'wiki' || !/^https?:\/\//i.test(href))) {
    tokens[idx].attrSet('data-note', href)
    tokens[idx].attrSet('href', '#')
    return defaultLinkOpen(tokens, idx, options, env, self)
  }
  tokens[idx].attrSet('target', '_blank')
  tokens[idx].attrSet('rel', 'noopener noreferrer')
  return defaultLinkOpen(tokens, idx, options, env, self)
}

const html = computed(() => md.render(props.content ?? ''))
</script>

<style scoped>
.md {
  line-height: 1.55;
}

.md :deep(> :first-child) {
  margin-top: 0;
}

.md :deep(> :last-child) {
  margin-bottom: 0;
}

.md :deep(p) {
  margin: 0 0 0.6em;
}

.md :deep(strong) {
  font-weight: 700;
}

.md :deep(em) {
  font-style: italic;
}

.md :deep(a) {
  text-decoration: underline;
  text-underline-offset: 2px;
}

.md :deep(ul),
.md :deep(ol) {
  margin: 0 0 0.6em;
  padding-left: 1.15rem;
}

.md :deep(ul) {
  list-style: square;
}

.md :deep(ol) {
  list-style: decimal;
}

.md :deep(li) {
  margin: 0.15em 0;
}

.md :deep(li > p) {
  margin: 0;
}

.md :deep(code) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.92em;
  background: rgba(127, 127, 127, 0.18);
  padding: 0.08em 0.3em;
}

.md :deep(pre) {
  margin: 0 0 0.6em;
  padding: 0.6rem 0.7rem;
  background: rgba(127, 127, 127, 0.16);
  overflow-x: auto;
}

.md :deep(pre code) {
  background: transparent;
  padding: 0;
  font-size: 0.88em;
}

.md :deep(blockquote) {
  margin: 0 0 0.6em;
  padding-left: 0.7rem;
  border-left: 2px solid rgba(127, 127, 127, 0.5);
  opacity: 0.85;
}

.md :deep(h1),
.md :deep(h2),
.md :deep(h3),
.md :deep(h4),
.md :deep(h5),
.md :deep(h6) {
  margin: 0.8em 0 0.35em;
  font-weight: 700;
  line-height: 1.3;
}

.md :deep(h1) {
  font-size: 1.25em;
}

.md :deep(h2) {
  font-size: 1.15em;
}

.md :deep(h3) {
  font-size: 1.05em;
}

.md :deep(hr) {
  margin: 0.8em 0;
  border: 0;
  border-top: 1px solid rgba(127, 127, 127, 0.4);
}

.md :deep(table) {
  width: 100%;
  margin: 0 0 0.6em;
  border-collapse: collapse;
  font-size: 0.95em;
}

.md :deep(th),
.md :deep(td) {
  border: 1px solid rgba(127, 127, 127, 0.4);
  padding: 0.25rem 0.4rem;
  text-align: left;
}

.md :deep(th) {
  font-weight: 700;
}

.md :deep(img) {
  max-width: 100%;
  height: auto;
}
</style>
