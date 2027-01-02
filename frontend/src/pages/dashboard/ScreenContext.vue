<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { handle } from '../../lib/pointsApi'
const props=defineProps<{compact?:boolean}>()
type Job={counts:Record<string,number>;processing:{vision:boolean;vision_warning:string;unclear:number;failures:number;elapsed:number;active:boolean;stage:string;warning:string}}
type Group={confidence:string;source:string;display:string;start:string;end:string;summary:string;ids:string[]}
type Context={days:string[];groups:Group[];folder:string}
const base='/api/desktop/screens'
const job=ref<Job>()
const data=ref<Context>()
const day=ref('')
const busy=ref(false)
const error=ref('')
const notice=ref('')
async function visionAction(retry=false){
  if(!job.value || busy.value)return
  if(retry && !confirm('Reprocess all low-confidence screenshots locally? Existing estimates will remain until each replacement is ready.'))return
  busy.value=true
  try{
    const url=retry?'/reprocess-unclear':'/vision?enabled='+!job.value.processing.vision
    const result=await handle<{count:number;active:boolean}>(await fetch(base+url,{method:'POST'}))
    notice.value=retry?result.count+' queued. '+(result.active?'':'Start local processing to continue.'):'Vision preference saved.'
    await refresh()
  }catch(e){error.value=String(e)}
  finally{busy.value=false}
}
let timer:number
let request=0
async function refresh(){
  const id=++request
  try{
    const next=await handle<Job>(await fetch(base+'/jobs',{cache:'no-store'}))
    if(id!==request)return
    job.value=next
    if(!props.compact){
      const result=await handle<Context>(await fetch(base+'/context?day='+encodeURIComponent(day.value),{cache:'no-store'}))
      if(id!==request)return
      data.value=result
      if(day.value && !result.days.includes(day.value)){day.value='';void refresh()}
    }
    error.value=''
  }catch(e){error.value=String(e)}
}
async function action(name:string){
  if(busy.value)return
  if(name==='start' && !confirm('Process existing and new screenshots using Windows OCR and Qwen on this computer? Daily summaries and evidence IDs are saved as plaintext Markdown in a separate local folder. Processing resumes at launch only if enabled in Screen privacy.'))return
  busy.value=true
  try{
    await handle(await fetch(base+(name==='folder'?'/context-folder':'/processing/'+name),{method:'POST'}))
    await refresh()
  }catch(e){error.value=String(e)}
  finally{busy.value=false}
}
onMounted(()=>{void refresh();timer=window.setInterval(()=>{if(!busy.value)void refresh()},6000)})
onUnmounted(()=>{request++;window.clearInterval(timer)})
</script>
<template>
  <section class="panel grid content-start gap-3">
    <header class="flex flex-wrap gap-2 items-center">
      <h2 class="grow">{{ compact?'Screen processing':'Screen context' }}</h2>
      <strong v-if="job" class="text-accent">{{ job.processing.active ? job.processing.stage || 'Queue active' : 'Processing off' }}</strong>
    </header>
    <p v-if="error" role="alert">{{error}}</p>
    <template v-if="job">
      <div class="grid gap-2 rounded-xl border border-[var(--divider)] p-4">
        <div class="flex items-center flex-wrap gap-3">
          <strong class="grow">Local visual analysis</strong>
          <label class="flex items-center gap-2"><input type="checkbox" role="switch" :disabled="busy" :checked="job.processing.vision" @change="visionAction()">{{job.processing.vision?'Enabled':'Disabled'}}</label>
        </div>
        <p>Windows OCR runs first. When text is ambiguous or the screen is mostly visual, Qwen3-VL 2B can inspect a resized image through local Ollama.</p>
        <small>High confidence indicates recognizable controls. Medium indicates a likely match. Low means the evidence needs review. These are estimates.</small>
        <div class="flex flex-wrap items-center gap-2">
          <RouterLink class="act" to="/dashboard/timeline?review=1">Review unclear ({{job.processing.unclear}})</RouterLink>
          <button class="act" :disabled="busy || !job.processing.unclear" @click="visionAction(true)">Reprocess unclear</button>
        </div>
        <p v-if="job.processing.vision_warning" role="alert">{{job.processing.vision_warning}}</p>
        <small v-if="notice" role="status">{{notice}}</small>
      </div>
      <p>{{job.counts.done || 0}} processed · {{job.counts.waiting || 0}} queued · {{job.counts.running || 0}} running · {{job.counts.deferred || 0}} deferred · {{job.counts.failed || 0}} failed</p>
      <small v-if="job.processing.elapsed">Current image · {{job.processing.elapsed}}s elapsed</small>
      <small v-if="job.processing.failures">{{job.processing.failures}} consecutive processing issues</small>
      <p v-if="job.processing.warning" role="alert">{{job.processing.warning}}</p>
      <div class="flex flex-wrap items-center gap-2">
        <button class="act primary" :disabled="busy" @click="action(job.processing.active?'pause':'start')">{{job.processing.active?'Pause processing':'Start local processing'}}</button>
        <button v-if="job.counts.failed" class="act" :disabled="busy" @click="action('retry')">Requeue failed</button>
        <RouterLink v-if="compact" class="act" to="/dashboard/memory?tab=screens">Screen context</RouterLink>
        <template v-else>
          <button class="act" :disabled="busy" @click="action('folder')">Open folder</button>
          <RouterLink class="act" to="/dashboard/settings?section=screens">Screen privacy</RouterLink>
        </template>
      </div>
    </template>
    <template v-if="!compact">
      <small>Processing is independent of capture. OCR text stays in memory unless you enable encrypted OCR search in Timeline. Daily plaintext files outside your vault contain broad activity estimates and evidence IDs. Deleting screenshots updates those files.</small>
      <RouterLink class="text-accent justify-self-start" to="/dashboard/timeline">Browse screenshot timeline</RouterLink>
      <small class="break-all">{{data?.folder}}</small>
    </template>
  </section>
  <section v-if="!compact && data" class="panel grid gap-4">
    <div class="flex flex-wrap items-center gap-3">
      <h2 class="grow">Daily observations</h2>
      <select v-if="data.days.length" v-model="day" aria-label="Observation date" class="max-w-60" @change="refresh">
        <option value="">Latest · {{data.days[0]}}</option>
        <option v-for="d in data.days" :key="d" :value="d">{{d}}</option>
      </select>
    </div>
    <p v-if="!data.groups.length">No observations yet. Save a screenshot and start local processing to see the first summary.</p>
    <small v-else>Times reflect individual samples in the original local time. Similar consecutive samples are grouped. Gaps don’t indicate inactivity.</small>
    <article v-for="g in data.groups" :key="g.ids[0]" class="grid gap-2 sm:grid-cols-[9rem_1fr]">
      <time class="text-accent tabular-nums">{{g.start}}{{g.end!==g.start?' – '+g.end:''}}<small class="block">{{g.display}}</small></time>
      <div class="min-w-0">
        <p>{{g.summary}}</p><small>{{g.confidence}} · {{g.source}}</small>
        <details><summary class="cursor-pointer text-sm">{{g.ids.length}} sample{{g.ids.length===1?'':'s'}} · Evidence IDs</summary>
          <code v-for="id in g.ids" :key="id" class="block break-all text-xs">{{id}}</code>
        </details>
      </div>
    </article>
  </section>
</template>
