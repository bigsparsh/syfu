<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref} from 'vue'
import {handle} from '../../lib/pointsApi'

type Frame={id:string;display:string;app:string;summary:string;role:string;quality:string;progress:string}
type Sample={time:string;id:string;frames:Frame[]}
type Session={start:string;end:string;minutes:number;labels:string[];samples:Sample[];uncertain:boolean;linked:boolean;plan:string;reason:string}
type Report={day:string;days:string[];sessions:Session[]}
const props=defineProps<{endpoint:string;initial:string}>()
const emit=defineEmits<{locate:[day:string,id:string];select:[day:string]}>()
const report=ref<Report>(), busy=ref(false), error=ref(''), query=ref(''), filter=ref('')
const duration=(n:number)=>n<60?n+' min':Math.floor(n/60)+'h'+(n%60?' '+n%60+'m':'')
const shown=computed(()=>report.value?.sessions.filter(s=>{
  if(filter.value==='linked'&&!s.linked || filter.value==='possible'&&(!s.plan||s.linked) ||
     filter.value==='uncertain'&&!s.uncertain)return false
  const text=[...s.labels,s.plan,...s.samples.flatMap(t=>t.frames.map(f=>f.app+' '+f.summary))]
  return text.join(' ').toLowerCase().includes(query.value.trim().toLowerCase())
})??[])
const total=computed(()=>shown.value.reduce((n,s)=>n+s.minutes,0))
const linked=computed(()=>shown.value.reduce((n,s)=>n+(s.linked?s.minutes:0),0))
const unknown=computed(()=>shown.value.reduce((n,s)=>n+(s.uncertain?s.minutes:0),0))
let request=0
async function load(day=''){
  const id=++request
  busy.value=true
  error.value=''
  try{
    const data=await handle<Report>(await fetch(props.endpoint+'/sessions'+(day?'?day='+encodeURIComponent(day):''),{cache:'no-store'}))
    if(id!==request)return
    report.value=data
    emit('select',data.day)
  }catch(e){if(id===request)error.value=String(e)}
  finally{if(id===request)busy.value=false}
}
onMounted(()=>void load(props.initial))
onUnmounted(()=>{request++})
</script>
<template>
  <section class="grid gap-4 min-w-0" :aria-busy="busy">
    <div class="panel grid gap-3">
      <header class="flex items-center flex-wrap gap-2">
        <h2 class="grow">Activity sessions</h2>
        <button class="act" :disabled="busy" @click="load()">Latest day</button>
        <button class="act" :disabled="busy" @click="load(report?.day)">Refresh</button>
      </header>
      <div class="controls">
        <label>Day<select :value="report?.day" :disabled="busy" @change="load(($event.target as HTMLSelectElement).value)">
          <option v-if="report&&!report.days.includes(report.day)" :value="report.day">{{report.day}}</option>
          <option v-for="d in report?.days" :key="d" :value="d">{{d}}</option>
        </select></label>
        <label>Find activity<input v-model="query" type="search" placeholder="Topic, app or plan"></label>
        <label>Show<select v-model="filter"><option value="">All sessions</option><option value="linked">Plan matches</option><option value="possible">Possible matches</option><option value="uncertain">Idle or unclear</option></select></label>
      </div>
      <div class="flex flex-wrap gap-x-6 gap-y-2">
        <strong>{{shown.length}} sessions</strong><span>{{duration(total)}} sampled</span>
        <span>{{duration(linked)}} matched</span><span>{{duration(unknown)}} idle or unclear</span>
      </div>
      <small>Each scheduled capture represents up to five minutes across all displays. Gaps break sessions. Manual screenshots add no time. Durations estimate visible activity.</small>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-else-if="busy" role="status">Grouping observations…</p>
    <p v-else-if="!shown.length">{{report?.sessions.length?'No sessions match these filters.':'No scheduled observations for this day.'}}</p>
    <template v-else-if="report">
      <article class="panel block-row" v-for="s in shown" :key="s.samples[0]!.id">
        <div class="times"><strong>{{s.start}} – {{s.end}}</strong><small>{{duration(s.minutes)}}</small></div>
        <div class="grid gap-2 min-w-0">
          <h3>{{s.labels.join(' / ')}}</h3>
          <div v-if="s.plan">
            <RouterLink class="text-accent" :to="{path:'/dashboard/analytics',query:{tab:'accountability',day:report.day}}">
              {{s.linked?'Matched':'Possible match'}} · {{s.plan}} &rarr;
            </RouterLink>
            <small class="block">{{s.reason}}</small>
          </div>
          <details>
            <summary>{{s.samples.length}} {{s.samples.length===1?'observation':'observations'}} · View evidence</summary>
            <div v-for="t in s.samples" :key="t.id" class="sample">
              <strong>{{t.time}}</strong>
              <div class="grid gap-2">
                <button v-for="frame in t.frames" :key="frame.id" class="text-left" @click="emit('locate',report.day,frame.id)">
                  <small class="text-accent">{{frame.display.replace(/^.*DISPLAY/i,'Display ')}} · {{frame.app}} {{frame.role==='active'?' · Focused':''}} · {{frame.quality||frame.progress}} &rarr;</small>
                  <span class="block">{{frame.summary||'No summary available'}}</span>
                </button>
              </div>
            </div>
          </details>
        </div>
        <button class="act" @click="emit('locate',report.day,s.samples[0]!.id)">Show on timeline &rarr;</button>
      </article>
    </template>
  </section>
</template>
<style scoped>
.controls{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,13rem),20rem));gap:12px}
.controls label,.times{display:grid;gap:5px;min-width:0}
.block-row{display:grid;grid-template-columns:9rem minmax(0,1fr) auto;align-items:start;gap:16px;overflow-wrap:anywhere}
.times{font-variant-numeric:tabular-nums;border-left:3px solid var(--color-accent);padding-left:12px}
h3{font-weight:600}
summary{cursor:pointer;font-size:.9rem}
.sample{display:grid;grid-template-columns:4rem minmax(0,1fr);border-top:1px solid var(--divider);margin-top:10px;padding-top:10px}
.sample button:hover{text-decoration:underline}
@media(max-width:850px){.block-row{grid-template-columns:minmax(0,1fr)}.block-row>.act{justify-self:start}}
</style>
