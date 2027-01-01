<script setup lang="ts">
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { computed, onMounted, ref } from 'vue'
import { handle } from '../../lib/pointsApi'
import VideoActions from './VideoActions.vue'
import { quarterNow } from '../../lib/quarters'
const fitQuarter = ref(false)

const props = defineProps<{ settings?: boolean; library?: boolean }>()
interface Video {
  interest?: string
  creator?: string
  published?: string
  approximate?: boolean
  latest?: boolean
  checked?: string
  id: string
  title: string
  channel: string
  duration: string
  reason: string
}
interface Feed {
  options: string[]
  goals: string[]
  ratedCount: number
  enabled: boolean
  configured: boolean
  interests: string[]
  channels: string[]
  picks: Video[]
  saved: Video[]
  hiddenCount: number
  notice?: string
}
const feed = ref<Feed>()
const enabled = ref(false)
const interests = ref('')
const goals = ref<string[]>([])
const channels = ref('')
const busy = ref(false)
const message = ref('')
type Rating = { video: Video; useful: boolean; ratedAt: string | null }
const ratings = ref<Rating[]>([])
const tab = ref<'picks' | 'later' | 'history'>('picks')
const later = computed(() => tab.value === 'later')
const history = computed(() => tab.value === 'history')
const search = ref('')
const choosing = ref(false)
const selectedTopics = ref<string[]>([])
const selectedChannels = ref<string[]>([])
const selection = computed(() => [...selectedTopics.value, ...selectedChannels.value])
function findVideos() {
  const params = new URLSearchParams()
  for (const term of selectedTopics.value) params.append('topic', term)
  for (const channel of selectedChannels.value) params.append('channel', channel)
  choosing.value = false
  void request('/refresh' + (selection.value.length ? '?' + params.toString() : ''))
}
function resetSelection() {
  selectedTopics.value = []
  selectedChannels.value = []
}
const age = ref('')
const usefulOnly = ref(false)
const budget = ref(0)
const topics = computed(() => [...new Set([
  ...(feed.value?.interests ?? []),
  ...(feed.value?.goals ?? []).map(goal => goal.slice(goal.indexOf(' · ') + 3)),
])])
const ratingMap = computed(() => new Map(ratings.value.map(r => [r.video.id, r])))
function duration(video: Video) {
  return /^\d+(:[0-5]\d){1,2}$/.test(video.duration)
    ? video.duration.split(':').reduce((n, part) => n * 60 + Number(part), 0) : 0
}
function runtime(list: Video[]) {
  const seconds = list.reduce((total, v) => total + duration(v), 0)
  const min = Math.ceil(seconds / 60)
  return min ? (min >= 60 ? Math.floor(min / 60) + 'h ' : '') + min % 60 + 'm' : 'Unknown length'
}
function clearFilters() {
  search.value = age.value = ''
  usefulOnly.value = favoritesOnly.value = fitQuarter.value = newestFirst.value = false
  minutes.value = budget.value = 0
}
async function switchTab(next: typeof tab.value) {
  clearFilters()
  tab.value = next
  message.value = ''
  if (next !== 'history') return
  busy.value = true
  try {
    ratings.value = await handle<Rating[]>(await fetch('/api/discovery/history'))
  } catch (e) {
    message.value = String(e)
  } finally {
    busy.value = false
  }
}
const minutes = ref(0)
const favoritesOnly = ref(false)
const newestFirst = ref(false)
const failed = ref<Record<string, number>>({})
const stamp = (video: Video) => Date.parse(video.published || '') || 0
function freshness(video: Video) {
  if (video.latest && video.checked && tab.value === 'picks' &&
      Date.now() - Date.parse(video.checked) < 86400000) return 'Latest upload'
  if (!stamp(video)) return 'Date unavailable'
  return Date.now() - stamp(video) <= 30 * 86400000 ? 'Recent' : 'Earlier'
}
function publishedLabel(video: Video) {
  if (!stamp(video)) return ''
  const days = Math.floor((Date.now() - stamp(video)) / 86400000)
  if (!video.approximate) return new Date(stamp(video)).toLocaleDateString(undefined, {dateStyle: 'medium'})
  if (days < 1) return 'Within 24 hours'
  const [amount, unit] = days >= 365 ? [Math.floor(days / 365), 'year'] as const
    : days >= 30 ? [Math.floor(days / 30), 'month'] as const : [days, 'day'] as const
  return 'About ' + amount + ' ' + unit + (amount === 1 ? '' : 's') + ' ago'
}
const allVideos = computed(() => history.value ? ratings.value.map(r => r.video)
  : (later.value ? feed.value?.saved : feed.value?.picks) ?? [])
const normalize = (name: string) => name.toLowerCase().replace(/^@/, '')
const videos = computed(() => {
  const favorites = new Set(feed.value?.channels.map(normalize))
  const matches = allVideos.value.filter(video => {
    const terms = [video.title, video.channel, video.creator, video.interest, video.reason]
    if (!terms.join(' ').toLowerCase().includes(search.value.trim().toLowerCase())) return false
    if (age.value && freshness(video) !== age.value) return false
    if (usefulOnly.value && !ratingMap.value.get(video.id)?.useful) return false
    if (favoritesOnly.value && !favorites.has(normalize(video.channel)) &&
        !favorites.has(normalize(video.creator || ''))) return false
    const limit = fitQuarter.value && quarterNow.value?.active != null ? quarterNow.value.minutes : minutes.value
    if (!limit && !(fitQuarter.value && quarterNow.value?.active != null)) return true
    const seconds = duration(video)
    return seconds > 0 && seconds <= limit * 60
  })
  if (newestFirst.value) matches.sort((a, b) => stamp(b) - stamp(a))
  if (later.value && budget.value) {
    let remaining = budget.value * 60
    return matches.filter(video => {
      const seconds = duration(video)
      if (!seconds || seconds > remaining) return false
      remaining -= seconds
      return true
    })
  }
  return props.library ? matches : matches.slice(0, 3)
})
const split = (value: string) => value.split(/[,\n]/).map(x => x.trim()).filter(Boolean)

async function request(path = '', method = 'POST') {
  if (busy.value) return
  busy.value = true
  message.value = ''
  try {
    const saving = method === 'PUT'
    const fields = [split(interests.value), split(channels.value)]
    if (saving && fields.some(list => list.length > 12 || list.some(term => [...term].length > 30))) {
      message.value = 'Use up to 12 entries per field and 30 characters per entry.'
      return
    }
    if (saving && enabled.value && !goals.value.length && fields.every(list => !list.length)) {
      message.value = 'Add an interest, channel or goal first.'
      return
    }
    const data = await handle<Feed>(await fetch('/api/discovery' + path, {
      method,
      ...(saving ? {
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          enabled: enabled.value,
          goals: goals.value,
          interests: fields[0],
          channels: fields[1],
        }),
      } : {}),
    }))
    feed.value = data
    if (!data.enabled && data.saved.length) tab.value = 'later'
    if (path.startsWith('/refresh')) clearFilters()
    if (method === 'GET' || saving) {
      enabled.value = data.enabled
      goals.value = [...data.goals]
      interests.value = data.interests.join(', ')
      channels.value = data.channels.join(', ')
    }
    message.value = data.notice || (saving ? 'Video preferences saved.' :
      path.startsWith('/watch/') ? 'Feedback saved. Select Find videos for updated picks.' : '')
  } catch (e) {
    message.value = e instanceof Error ? e.message : 'Could not load videos.'
  } finally {
    busy.value = false
  }
}
onMounted(() => request('', 'GET'))
</script>

<template>
  <section v-if="library || settings || !feed?.configured || feed.enabled || feed.saved.length"
    class="planner" :class="{ 'max-w-xl': settings, panel: !library, 'video-library': library }" aria-label="YouTube suggestions">
    <template v-if="!feed">
      <button v-if="!busy" class="act" @click="request('', 'GET')">Retry video preferences</button>
      <p v-else>Loading video preferences…</p>
    </template>
    <form v-else-if="settings" @submit.prevent="request('', 'PUT')" @input="message = ''">
      <fieldset class="grid gap-4 min-w-0" :disabled="busy">
        <h2>YouTube suggestions</h2>
        <label><input type="checkbox" v-model="enabled" /> Suggest videos on Home and YouTube</label>
        <p>When you select Find videos, SYFU sends the selected terms to search providers and may search YouTube directly.
          Your tasks and chats stay out of the search. No YouTube sign-in is needed.</p>
        <div class="field-grid">
        <label>Interests
          <input v-model="interests" placeholder="Linear algebra, filmmaking, jazz" />
        </label>
        <label>YouTube channels
          <input v-model="channels" placeholder="3Blue1Brown, Veritasium" />
        </label>
        </div>
        <p>Separate names with commas. Use up to 12 per field and 30 characters per name.
          Use exact @handles to check latest uploads. Other creators may appear.
          When enabled, thumbnails load from YouTube. Hide Videos in Home → Customize to keep suggestions on the YouTube page only.</p>
        <div v-if="feed.options.length">
          <h2>Learning goals</h2>
          <p>Include up to 12 project or agenda titles in searches. Renamed titles need your approval again.</p>
          <div class="max-h-48 overflow-auto grid gap-2 mt-2">
            <label v-for="option in feed.options" :key="option">
              <input type="checkbox" v-model="goals" :value="option"
                :disabled="goals.length >= 12 && !goals.includes(option)" /> {{ option }}
            </label>
          </div>
        </div>
        <div class="flex flex-wrap gap-2">
          <button class="act primary">Save video preferences</button>
          <button type="button" v-if="feed.ratedCount" class="act" @click="request('/reset/ratings')">
            Reset viewing feedback ({{ feed.ratedCount }})
          </button>
          <button type="button" v-if="feed.hiddenCount" class="act" @click="request('/reset/hidden')">
            Reset hidden videos ({{ feed.hiddenCount }})
          </button>
        </div>
        <RouterLink v-if="feed.enabled" class="underline" to="/dashboard/youtube">Open YouTube →</RouterLink>
      </fieldset>
    </form>
    <template v-else>
      <div class="flex flex-wrap gap-3 items-center">
        <h2 v-if="library">Video library</h2>
        <h2 v-else>{{ feed.enabled || !feed.configured ? 'YouTube suggestions' : 'Watch later' }}</h2>
        <RouterLink v-if="!library" class="text-accent" to="/dashboard/youtube">Open library →</RouterLink>
        <RouterLink class="ml-auto underline" to="/dashboard/settings?section=videos">
          {{ feed.enabled ? 'Edit interests' : 'Set up suggestions' }}
        </RouterLink>
      </div>
      <div v-if="!feed.configured" class="flex flex-wrap items-center gap-3">
        <p>Want video ideas based on your interests and favorite channels?</p>
        <button class="act" :disabled="busy" @click="request('', 'PUT')">No thanks</button>
      </div>
      <div v-if="library || feed.enabled" v-glide="tab" class="glide flex flex-wrap items-center gap-2 mt-3">
        <button class="act" :class="{ primary: tab === 'picks' }" :aria-pressed="tab === 'picks'"
          :disabled="busy" @click="switchTab('picks')">For you</button>
        <button class="act" :class="{ primary: later }" :aria-pressed="later" :disabled="busy" @click="switchTab('later')">
          Watch later ({{ feed.saved.length }})
        </button>
        <button v-if="library" class="act" :class="{ primary: history }" :aria-pressed="history"
          :disabled="busy" @click="switchTab('history')">Rated ({{ feed.ratedCount }})</button>
        <button v-if="feed.enabled && tab === 'picks' && !library" class="act ml-auto" :disabled="busy" @click="request('/refresh')">
          {{ busy ? 'Updating…' : 'Find videos' }}
        </button>
      </div>
      <div v-if="library && tab === 'picks' && feed.enabled" class="panel mt-4 discovery-controls">
        <div class="topic-search">
          <div>
            <label for="topic-toggle">Find recommendations for</label>
            <button id="topic-toggle" type="button" class="act topic-toggle" :disabled="busy"
              aria-label="Find recommendations for" :aria-expanded="choosing"
              aria-controls="topic-choices" @click="choosing = !choosing">
              <span class="truncate">{{ selection.length ? selection.join(' · ') : 'All interests, goals and channels' }}</span>
              <span aria-hidden="true">{{ choosing ? '−' : '+' }}</span>
            </button>
          </div>
          <button class="act primary" :disabled="busy" @click="findVideos">
            {{ busy ? 'Updating…' : 'Find videos' }}
          </button>
        </div>
        <p class="mt-2">Find up to 18 videos using approved topics. Home shows three picks. Saved videos stay in Watch later.</p>
        <div id="topic-choices" v-show="choosing" class="topic-choices"
          @keydown.esc="choosing = false; $el.querySelector('#topic-toggle')?.focus()">
          <fieldset v-if="topics.length">
            <legend>Interests &amp; learning goals</legend>
            <label v-for="term in topics" :key="term">
              <input type="checkbox" v-model="selectedTopics" :value="term" />{{ term }}
            </label>
          </fieldset>
          <fieldset v-if="feed.channels.length">
            <legend>Channels</legend>
            <label v-for="name in feed.channels" :key="name">
              <input type="checkbox" v-model="selectedChannels" :value="name" />{{ name }}
            </label>
          </fieldset>
          <div class="flex flex-wrap items-center gap-2">
            <button class="act" @click="resetSelection">Use all topics and channels</button>
            <button class="act" @click="choosing = false">Done</button>
          </div>
        </div>
        <div v-if="selection.length && !choosing" class="col-span-full flex flex-wrap gap-2">
          <button v-for="term in selectedTopics" :key="'topic-' + term" class="act" :disabled="busy"
            :aria-label="'Remove topic ' + term" @click="selectedTopics = selectedTopics.filter(t => t !== term)">{{ term }} ×</button>
          <button v-for="name in selectedChannels" :key="'channel-' + name" class="act" :disabled="busy"
            :aria-label="'Remove channel ' + name" @click="selectedChannels = selectedChannels.filter(c => c !== name)">{{ name }} ×</button>
        </div>
      </div>
      <p v-if="library && tab === 'picks' && feed.configured && !feed.enabled" class="mt-3">
        Suggestions are off. Set up suggestions to discover videos or browse your saved and rated lists.
      </p>
      <p v-if="history" class="mt-3">Only videos you rated in SYFU appear here. Reset viewing feedback in Settings to clear this list.</p>
      <div v-if="library && later && feed.saved.length" class="panel mt-4 discovery-controls">
        <div>
        <h2>Plan a viewing session</h2>
        <label>Time available
          <select v-model="budget">
            <option :value="0">Show all saved videos</option>
            <option v-for="n in [15, 30, 45, 60, 90, 120]" :key="n" :value="n">{{ n }} minutes</option>
          </select>
        </label>
        </div>
        <p class="mt-2">Videos are picked in list order until the remaining time is too short. Unknown lengths are excluded from timed sessions.</p>
      </div>
      <p class="mt-3" v-if="later && !allVideos.length">Save a video to watch it here later.</p>
      <p class="mt-3 break-words" v-if="tab === 'picks' && feed.enabled && !library">
        {{ [...feed.goals, ...feed.interests, ...feed.channels].join(' · ') }}
      </p>
      <div v-if="allVideos.length" class="video-filters mt-4">
        <div class="filter-fields" :class="{ 'single-field': !library }">
          <template v-if="library">
            <label>Search this list
              <input type="search" placeholder="Title, channel or topic" v-model="search" />
            </label>
            <label>Upload age
              <select v-model="age">
                <option value="">All uploads</option>
                <option v-if="tab === 'picks'">Latest upload</option>
                <option>Recent</option><option>Earlier</option><option>Date unavailable</option>
              </select>
            </label>
          </template>
          <label>Video length
            <select :disabled="fitQuarter && quarterNow?.active != null" v-model="minutes">
              <option :value="0">Any length</option>
              <option v-for="n in [5, 10, 20, 30, 60]" :key="n" :value="n">Up to {{ n }} min</option>
            </select>
          </label>
        </div>
        <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
          <label v-if="history"><input type="checkbox" v-model="usefulOnly" /> Useful only</label>
          <label v-if="quarterNow?.active != null">
            <input type="checkbox" v-model="fitQuarter" /> Fits Q{{ quarterNow.active + 1 }} · {{ quarterNow.minutes }} min free now
          </label>
          <label v-if="feed.channels.length">
            <input type="checkbox" v-model="favoritesOnly" /> My channels only
          </label>
          <label><input type="checkbox" v-model="newestFirst" /> Newest first</label>
          <button class="act" v-if="library" @click="clearFilters">Clear filters</button>
        </div>
      </div>
      <p v-if="allVideos.length && !videos.length" class="mt-3">No matches. Try a longer time or clear the filters.</p>
      <p v-if="library && videos.length" class="mt-4 tabular-nums">
        {{ videos.length }} {{ videos.length === 1 ? 'video' : 'videos' }} · {{ runtime(videos) }}
        <span v-if="videos.some(v => !duration(v))">(known durations only)</span>
      </p>
      <div v-reveal="tab" class="video-grid mt-3" v-if="videos.length">
        <article v-actions v-for="video in videos" :key="video.id" class="video-card min-w-0 flex flex-col gap-3">
          <a class="group font-semibold break-words" target="_blank" rel="noopener noreferrer"
            :href="'https://www.youtube.com/watch?v=' + video.id">
            <div class="relative rounded-xl aspect-video overflow-hidden bg-zinc-900 grid place-items-center mb-3">
              <img v-if="feed.enabled && (failed[video.id] || 0) < 2" alt="" loading="lazy"
                referrerpolicy="no-referrer" class="absolute inset-0 size-full object-cover transition-transform group-hover:scale-105"
                :src="'https://i.ytimg.com/vi/' + video.id + (failed[video.id] ? '/hqdefault.jpg' : '/mqdefault.jpg')"
                @error="failed[video.id] = (failed[video.id] || 0) + 1" />
              <span v-else aria-hidden="true" class="text-zinc-400 text-2xl">▶</span>
              <span v-if="video.duration" aria-hidden="true" class="absolute right-2 bottom-2 rounded-md bg-black/90 px-2 py-1 text-xs tabular-nums">{{ video.duration }}</span>
            </div>
            <span class="group-hover:underline">{{ video.title }} ↗</span>
          </a>
          <div class="flex flex-wrap items-center gap-2 text-xs">
            <span class="rounded-full px-2 py-1 font-semibold" :title="freshness(video) === 'Latest upload'
              ? 'Latest on the creator’s Videos tab when checked ' + new Date(video.checked!).toLocaleString()
              : 'Recent means published within the past 30 days'"
              :class="freshness(video) === 'Latest upload' ? 'bg-emerald-400/15 text-emerald-300'
                : freshness(video) === 'Recent' ? 'bg-sky-400/15 text-sky-300' : 'bg-zinc-800 text-zinc-300'">
              {{ freshness(video) }}
            </span>
            <span class="text-zinc-400">{{ publishedLabel(video) }}</span>
            <span class="sr-only">{{ video.duration }}</span>
          </div>
          <p class="break-words">{{ video.channel }}</p>
          <span class="text-xs text-accent break-words">{{ video.interest ? 'Matches ' + video.interest : video.creator ? 'From your channels' : 'Based on ' + video.reason }}</span>
          <p v-if="history" class="mt-auto">
            {{ ratingMap.get(video.id)?.useful ? 'Useful' : 'Less like this' }}
            <span v-if="ratingMap.get(video.id)?.ratedAt"> · {{ new Date(ratingMap.get(video.id)!.ratedAt!).toLocaleDateString() }}</span>
          </p>
          <VideoActions v-else :id="video.id" :duration="video.duration" :disabled="busy"
            @rate="request('/watch/' + video.id + '?weight=' + $event)" />
          <div v-if="!history" class="flex flex-wrap gap-2 mt-auto">
            <ItemMenu label="Video">
              <button v-if="later" class="act" :disabled="busy" @click="request('/remove/' + video.id)">Remove</button>
              <template v-else>
                <button class="act" :disabled="busy" @click="request('/save/' + video.id)">Save video</button>
                <button class="act" :disabled="busy" @click="request('/hide/' + video.id)">Hide</button>
              </template>
            </ItemMenu>
          </div>
        </article>
      </div>
    </template>
    <p role="status" class="mt-2 break-words" v-if="message">{{ message }}</p>
  </section>
</template>

<style scoped>
.video-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 265px), 1fr));
  gap: var(--gap);
}
@media (min-width: 1280px) {
  .panel .video-grid { grid-template-columns: repeat(3, minmax(0,1fr)) }
}
.video-card {
  padding: 14px;
  border: 1px solid var(--divider);
  border-radius: var(--radius-panel);
  background: var(--surface);
}
.video-library { container-type: inline-size }
.discovery-controls, .topic-search, .video-filters, .filter-fields {
  display: grid;
  align-items: end;
  gap: 12px;
  min-width: 0;
}
.discovery-controls { align-items: center; grid-template-columns: minmax(0, 470px) minmax(0, 480px); gap: 24px }
.discovery-controls p { margin: 0 }
.topic-search { grid-template-columns: minmax(0, 350px) max-content }
.topic-search .act { min-height: 43px }
.topic-toggle {
  display: flex; align-items: center; justify-content: space-between;
  gap: 8px; width: 100%; margin-top: 5px; font-size: 14px; text-align: left;
}
.topic-choices { grid-column: 1/-1; display: grid; gap: 16px }
.topic-choices fieldset {
  display: grid; min-width: 0; gap: 8px;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr));
}
.topic-choices legend { margin-bottom: 8px; color: var(--color-zinc-400) }
.topic-choices label {
  padding: 9px 12px; border: 1px solid var(--divider); border-radius: var(--radius-control);
  cursor: pointer;
}
.topic-choices label:has(:checked) { border-color: var(--color-accent); background: var(--control) }
.filter-fields { grid-template-columns: minmax(0, 300px) repeat(2, minmax(0, 175px)) }
.filter-fields.single-field { grid-template-columns: minmax(0, 180px) }
.video-filters { grid-template-columns: minmax(0, 1fr) }
.video-filters label { min-width: 0 }
@container (min-width: 1150px) {
  .video-library .video-filters { grid-template-columns: minmax(0, 674px) 1fr; gap: 20px }
  .video-library .video-filters > .flex { min-height: 43px }
}
@container (max-width: 840px) {
  .discovery-controls { grid-template-columns: minmax(0,1fr); gap: 12px }
}
@container (max-width: 560px) {
  .topic-search { grid-template-columns: minmax(0,1fr) }
  .filter-fields { grid-template-columns: repeat(2, minmax(0,1fr)) }
  .filter-fields > label:first-child { grid-column: 1 / -1 }
}
</style>
