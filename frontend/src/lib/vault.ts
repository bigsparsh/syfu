import MarkdownIt from 'markdown-it'

export type VaultNote = { id: string; title: string; body: string }
export const isIndex = (n: VaultNote) => n.id.startsWith('md-') && n.title === 'brain/index.md'
export function category(n: VaultNote) {
  if (isIndex(n)) return 'Index'
  if (n.id.startsWith('auto-')) return 'Activity'
  if (!n.id.startsWith('md-')) return 'Personal'
  if (n.title.startsWith('context/')) return 'Context'
  return n.title.split('/').slice(1, -1).join(' / ') || 'Notes'
}
export function label(n: VaultNote) {
  if (isIndex(n)) return 'Memory index'
  return n.id.startsWith('md-') ? n.title.split('/').pop()!.replace(/\.md$/i, '') : n.title
}

export function wiki(md: InstanceType<typeof MarkdownIt>) {
  md.inline.ruler.before('link', 'wikilink', (state, silent) => {
    if (state.linkLevel || !state.src.startsWith('[[', state.pos)) return false
    const end = state.src.indexOf(']]', state.pos + 2)
    if (end < 0 || end + 2 > state.posMax) return false
    const [path, alias] = state.src.slice(state.pos + 2, end).split('|')
    if (!path?.trim() || /[\n\r\[\]]/.test(path)) return false
    if (!silent) {
      const token = state.push('link_open', 'a', 1)
      token.attrSet('href', path.trim())
      token.markup = 'wiki'
      state.push('text', '', 0).content = alias?.trim() || path.trim()
      state.push('link_close', 'a', -1)
    }
    state.pos = end + 2
    return true
  })
}

const parser = new MarkdownIt({ html: false }).use(wiki)
const normalize = (name: string) => name.normalize('NFC').toLowerCase().replace(/\.md$/, '')
export function vault(notes: VaultNote[]) {
  const paths = new Map<string, VaultNote | null>()
  const names = new Map<string, VaultNote | null>()
  function add(map: typeof paths, key: string, n: VaultNote) {
    map.set(key, map.has(key) ? null : n)
  }
  for (const n of notes) {
    const path = normalize(n.title)
    if (n.id.startsWith('md-')) add(paths, path, n)
    add(names, path.split('/').pop()!, n)
  }
  function resolve(from: VaultNote, raw: string) {
    let path = raw.split('#')[0]!
    if (!path) return from
    try { path = decodeURIComponent(path) } catch { return }
    if (/^[a-z]+:|^\/\/|\\/i.test(path)) return
    const fromDir = from.id.startsWith('md-') ? from.title.split('/').slice(0,-1) : ['brain']
    function relative(base: string[]) {
      const parts = [...base]
      for (const part of path.split('/')) {
        if (part === '..') {
          if (!parts.length) return
          parts.pop()
        } else if (part && part !== '.') parts.push(part)
      }
      return paths.get(normalize(parts.join('/')))
    }
    return relative(path.startsWith('/') ? ['brain'] : fromDir) ?? relative(['brain']) ??
      relative([]) ?? names.get(normalize(path)) ?? undefined
  }
  const outgoing = new Map<string, Set<VaultNote>>()
  const incoming = new Map<string, Set<VaultNote>>()
  function connect(from: VaultNote, to: VaultNote) {
    if (from.id === to.id) return
    if (!outgoing.has(from.id)) outgoing.set(from.id, new Set())
    if (!incoming.has(to.id)) incoming.set(to.id, new Set())
    outgoing.get(from.id)!.add(to)
    incoming.get(to.id)!.add(from)
  }
  for (const n of notes) {
    if (isIndex(n) && !n.body.trim()) {
      for (const item of notes) if (item.title.startsWith('brain/') || category(item) === 'Personal') connect(n,item)
    }
    if (!n.body.includes('[')) continue
    for (const token of parser.parse(n.body, {})) {
      for (const child of token.children ?? []) {
        if (child.type !== 'link_open') continue
        const target = resolve(n,String(child.attrGet('href') ?? ''))
        if (target) connect(n,target)
      }
    }
  }
  return { resolve, incoming, outgoing }
}
