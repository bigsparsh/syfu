// ---------------------------------------------------------------------------
// Streaming client for the backend chat API (proxied through `/api` in dev).
//
// The backend owns chat-thread ids: the first message for a thread omits
// `prompt_id`, and the `meta`/`done` events carry the generated UUID. Send it
// back on later messages to continue the same thread.
// ---------------------------------------------------------------------------

import { preferences } from './workspace'
import { appearance } from './appearance'

export interface ToolEvent {
  type: 'tool'
  id: string
  name: string
  phase: 'running' | 'done' | 'failed'
  input?: string
  result?: string
  questionState?: { index: number; answers: { choices: string[]; text: string }[] }
  reviewToken?: string
  truncated?: boolean
}

export interface MemorySource {
  id: string
  title: string
  updated: string
  reason: 'pinned' | 'matched'
  url: string
}

export interface ChatHandlers {
  onSources?: (sources: MemorySource[]) => void
  onTool?: (event: ToolEvent) => void
  onMeta?: (promptId: string) => void
  onToken?: (text: string) => void
  onStatus?: (toolName: string) => void
  onDone?: (promptId: string) => void
  onError?: (detail: string) => void
}

interface ChatEvent {
  sources?: MemorySource[]
  type: 'sources' | 'meta' | 'token' | 'status' | 'done' | 'error'
  prompt_id?: string
  text?: string
  message?: string
  detail?: string
}

const ENDPOINT = '/api/chat/stream'

function dispatch(event: ChatEvent | ToolEvent, handlers: ChatHandlers) {
  switch (event.type) {
    case 'sources':
      handlers.onSources?.(event.sources ?? [])
      break
    case 'tool':
      handlers.onTool?.(event)
      break
    case 'meta':
      if (event.prompt_id) handlers.onMeta?.(event.prompt_id)
      break
    case 'token':
      if (event.text) handlers.onToken?.(event.text)
      break
    case 'status':
      if (event.message) handlers.onStatus?.(event.message)
      break
    case 'done':
      if (event.prompt_id) handlers.onDone?.(event.prompt_id)
      break
    case 'error':
      handlers.onError?.(event.detail ?? 'The assistant failed to reply.')
      break
  }
}

async function readError(res: Response): Promise<string> {
  let detail = `HTTP ${res.status}`
  try {
    const body = await res.json()
    if (body && body.detail) {
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    }
  } catch {
    /* non-json error body */
  }
  return detail
}

/** Stream a message to the assistant. Resolves when the stream is finished. */
export async function streamChat(
  message: string,
  promptId: string | null,
  handlers: ChatHandlers = {},
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(ENDPOINT, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, prompt_id: promptId || null, display: {
      mode: appearance.mode, accent: appearance.accent, start: preferences.start,
      end: preferences.end, compact: preferences.compact, collapsed: preferences.collapsed,
    } }),
    signal,
  })

  if (!res.ok) {
    throw new Error(await readError(res))
  }
  if (!res.body) {
    throw new Error('The chat stream could not be opened.')
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  const consumeLine = (line: string) => {
    const trimmed = line.trim()
    if (!trimmed) return
    try {
      dispatch(JSON.parse(trimmed) as ChatEvent, handlers)
    } catch {
      /* ignore malformed keep-alive lines */
    }
  }

  while (true) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })

    let newline = buffer.indexOf('\n')
    while (newline !== -1) {
      consumeLine(buffer.slice(0, newline))
      buffer = buffer.slice(newline + 1)
      newline = buffer.indexOf('\n')
    }
  }

  buffer += decoder.decode()
  consumeLine(buffer)
}
