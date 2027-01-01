<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { handle } from '../../lib/pointsApi'
import VideoActions from './VideoActions.vue'
import { quarterNow } from '../../lib/quarters'
const fitQuarter = ref(false)

defineProps<{ settings?: boolean }>()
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
const later = ref(false)
const minutes = ref(0)
const favoritesOnly = ref(false)
const newestFirst = ref(false)
const failed = ref<Record<string, number>>({})
const stamp = (video: Video) => Date.parse(video.published || '') || 0
function freshness(video: Video) {
  if (video.latest && video.checked && !later.value &&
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
const allVideos = computed(() => (later.value ? feed.value?.saved : feed.value?.picks) ?? [])
const normalize = (name: string) => name.toLowerCase().replace(/^@/, '')
const videos = computed(() => {
  const favorites = new Set(feed.value?.channels.map(normalize))
  const matches = allVideos.value.filter(video => {
    if (favoritesOnly.value && !favorites.has(normalize(video.channel)) &&
        !favorites.has(normalize(video.creator || ''))) return false
    const limit = fitQuarter.value && quarterNow.value?.active != null ? quarterNow.value.minutes : minutes.value
    if (!limit && !(fitQuarter.value && quarterNow.value?.active != null)) return true
    if (!/^\d+(:[0-5]\d){1,2}$/.test(video.duration)) return false
    const seconds = video.duration.split(':').reduce((n, part) => n * 60 + Number(part), 0)
    return seconds <= limit * 60
  })
  return newestFirst.value ? matches.sort((a, b) => stamp(b) - stamp(a)) : matches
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
    if (!data.enabled && data.saved.length) later.value = true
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
  <section v-if="settings || !feed?.configured || feed.enabled || feed.saved.length"
    class="planner panel mt-3" :class="{ 'max-w-xl': settings }" aria-label="YouTube suggestions">
    <template v-if="!feed">
      <button v-if="!busy" class="act" @click="request('', 'GET')">Retry video preferences</button>
      <p v-else>Loading video preferences…</p>
    </template>
    <form v-else-if="settings" @submit.prevent="request('', 'PUT')" @input="message = ''">
      <fieldset class="grid gap-4 min-w-0" :disabled="busy">
        <h2>YouTube suggestions</h2>
        <label><input type="checkbox" v-model="enabled" /> Suggest videos on Home</label>
        <p>When you select Find videos on Home, SYFU sends these terms to search providers and may search YouTube directly.
          Your tasks and chats stay out of the search. No YouTube sign-in is needed.</p>
        <label>Interests
          <input v-model="interests" placeholder="Linear algebra, filmmaking, jazz" />
        </label>
        <label>YouTube channels
          <input v-model="channels" placeholder="3Blue1Brown, Veritasium" />
        </label>
        <p>Separate names with commas. Use up to 12 per field and 30 characters per name.
          Use exact @handles to check latest uploads. Other creators may appear.
          When enabled, thumbnails load from YouTube on Home.</p>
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
        <RouterLink v-if="feed.enabled" class="underline" to="/dashboard/home">View videos on Home →</RouterLink>
      </fieldset>
    </form>
    <template v-else>
      <div class="flex flex-wrap gap-3 items-center">
        <h2>{{ feed.enabled || !feed.configured ? 'YouTube suggestions' : 'Watch later' }}</h2>
        <RouterLink class="ml-auto underline" to="/dashboard/settings?section=videos">
          {{ feed.enabled ? 'Edit interests' : 'Set up suggestions' }}
        </RouterLink>
      </div>
      <div v-if="!feed.configured" class="flex flex-wrap items-center gap-3">
        <p>Want video ideas based on your interests and favorite channels?</p>
        <button class="act" :disabled="busy" @click="request('', 'PUT')">No thanks</button>
      </div>
      <div v-if="feed.enabled" class="flex flex-wrap items-center gap-2 mt-3">
        <button class="act" :class="{ primary: !later }" :disabled="busy" @click="later = false">For you</button>
        <button class="act" :class="{ primary: later }" :disabled="busy" @click="later = true">
          Watch later ({{ feed.saved.length }})
        </button>
        <button v-if="feed.enabled && !later" class="act ml-auto" :disabled="busy" @click="request('/refresh')">
          {{ busy ? 'Updating…' : 'Find videos' }}
        </button>
      </div>
      <p class="mt-3" v-if="later && !allVideos.length">Save a video to watch it here later.</p>
      <p class="mt-3 break-words" v-if="!later && feed.enabled">
        {{ [...feed.goals, ...feed.interests, ...feed.channels].join(' · ') }}
      </p>
      <div v-if="allVideos.length" class="flex flex-wrap items-center gap-4 mt-3">
        <label v-if="quarterNow?.active != null">
          <input type="checkbox" v-model="fitQuarter" /> Fits Q{{ quarterNow.active + 1 }} · {{ quarterNow.minutes }} min free now
        </label>
        <select aria-label="Video length" :disabled="fitQuarter && quarterNow?.active != null" v-model="minutes">
          <option :value="0">Any length</option>
          <option v-for="n in [5, 10, 20, 30, 60]" :key="n" :value="n">Up to {{ n }} min</option>
        </select>
        <label v-if="feed.channels.length">
          <input type="checkbox" v-model="favoritesOnly" /> My channels only
        </label>
        <label><input type="checkbox" v-model="newestFirst" /> Newest first</label>
        <p v-if="!videos.length">No matches. Try a longer time or clear the channel filter.</p>
      </div>
      <div class="grid gap-3 mt-3 sm:grid-cols-2 xl:grid-cols-3" v-if="videos.length">
        <article v-for="video in videos" :key="video.id" class="border border-white/15 p-4 min-w-0 flex flex-col gap-3">
          <a class="group font-semibold break-words" target="_blank" rel="noopener noreferrer"
            :href="'https://www.youtube.com/watch?v=' + video.id">
            <div class="relative aspect-video overflow-hidden bg-zinc-900 grid place-items-center mb-3">
              <img v-if="feed.enabled && (failed[video.id] || 0) < 2" alt="" loading="lazy"
                referrerpolicy="no-referrer" class="absolute inset-0 size-full object-cover transition-transform group-hover:scale-105"
                :src="'https://i.ytimg.com/vi/' + video.id + (failed[video.id] ? '/hqdefault.jpg' : '/mqdefault.jpg')"
                @error="failed[video.id] = (failed[video.id] || 0) + 1" />
              <span v-else aria-hidden="true" class="text-zinc-400 text-2xl">▶</span>
              <span v-if="video.duration" aria-hidden="true" class="absolute right-2 bottom-2 bg-black/90 px-2 py-1 text-xs tabular-nums">{{ video.duration }}</span>
            </div>
            <span class="group-hover:underline">{{ video.title }} ↗</span>
          </a>
          <div class="flex flex-wrap items-center gap-2 text-xs">
            <span class="px-2 py-1 font-semibold" :title="freshness(video) === 'Latest upload'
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
          <span class="text-xs text-sky-300 break-words">{{ video.interest ? 'Matches ' + video.interest : video.creator ? 'From your channels' : 'Based on ' + video.reason }}</span>
          <VideoActions :id="video.id" :duration="video.duration" :disabled="busy"
            @rate="request('/watch/' + video.id + '?weight=' + $event)" />
          <div class="flex flex-wrap gap-2 mt-auto">
            <button v-if="later" class="act" :disabled="busy" @click="request('/remove/' + video.id)">Remove</button>
            <template v-else>
              <button class="act" :disabled="busy" @click="request('/save/' + video.id)">Save video</button>
              <button class="act" :disabled="busy" @click="request('/hide/' + video.id)">Hide</button>
            </template>
          </div>
        </article>
      </div>
    </template>
    <p role="status" class="mt-2 break-words" v-if="message">{{ message }}</p>
  </section>
</template>
