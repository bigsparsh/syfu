<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { handle } from '../../lib/pointsApi'
import { today } from '../../lib/workspace'

type Stats={sampled:number;productive:number;off:number;idle:number;rest:number;unknown:number;deep:number;switches:number}
type Period=Stats&{day:string;days:number;frozen:boolean}
type Span={day:string;start:string;minutes:number;id:string}
type Report={
  day:string;end:string;weeks:Period[];daily:Period[];hours:Stats[];blocks:Stats[]
  apps:(Stats&{name:string})[]
  deep:(Span&{title:string;end:string})[]
  distractions:(Span&{app:string})[]
  tasks:{day:string;title:string;minutes:number;estimate:number|null;complete:boolean}[]
}
const date=ref(today()),minimum=ref(25),report=ref<Report>(),loading=ref(false),error=ref('')
const selectedHour=ref(0)
const current=computed(()=>report.value?.weeks.at(-1))
const duration=(n:number)=>n<60?n+' min':Math.floor(n/60)+'h'+(n%60?' '+n%60+'m':'')
const percent=(n:number,d:number)=>d?Math.round(n/d*100)+'%':'—'
const clock=(n:number)=>String(n).padStart(2,'0')+':00'
const short=(d:string)=>new Date(d+'T12:00:00').toLocaleDateString(undefined,{month:'short',day:'numeric'})
const account=(day:string)=>({path:'/dashboard/analytics',query:{tab:'accountability',day}})
const frame=(id:string)=>({path:'/dashboard/timeline',query:{evidence:id}})
const peak=computed(()=>Math.max(1,...(report.value?.hours.map(h=>h.sampled)??[])))
const best=computed(()=>report.value?.hours.map((h,i)=>({i,...h})).filter(h=>h.productive).sort((a,b)=>b.productive-a.productive).slice(0,3)??[])
const hour=computed(()=>report.value?.hours[selectedHour.value])
const distraction=computed(()=>report.value?.apps.filter(a=>a.off).sort((a,b)=>b.off-a.off)[0])
const segments=['productive','off','idle','rest','unknown'] as const
const labels={productive:'Productive',off:'Distraction',idle:'Idle',rest:'Break',unknown:'Unresolved'}
const switchRate=(s:Stats)=>s.sampled>s.idle+s.rest?(s.switches*60/(s.sampled-s.idle-s.rest)).toFixed(1):'—'
const summary=(s:Stats)=>segments.map(k=>labels[k]+' '+duration(s[k])).join(' · ')
let request=0
async function load(){
  const id=++request
  report.value=undefined
  error.value=''
  loading.value=false
  if(!date.value)return
  loading.value=true
  try{
    const data=await handle<Report>(await fetch('/api/desktop/screens/behavior?day='+encodeURIComponent(date.value)+'&minimum='+minimum.value,{cache:'no-store'}))
    if(id!==request)return
    report.value=data
    selectedHour.value=best.value[0]?.i??Math.max(0,data.hours.findIndex(h=>h.sampled))
  }catch(e){if(id===request)error.value=String(e)}
  finally{if(id===request)loading.value=false}
}
function move(n:number){
  const d=new Date((date.value||today())+'T12:00:00Z')
  d.setUTCDate(d.getUTCDate()+7*n)
  date.value=d.toISOString().slice(0,10)
}
watch([date,minimum],load,{immediate:true})
onUnmounted(()=>{request++})
</script>
<template>
  <section class="behavior page-grid" :aria-busy="loading">
    <header class="flex flex-wrap gap-2 items-center">
      <button class="act" aria-label="Previous week" @click="move(-1)">←</button>
      <input type="date" v-model="date" aria-label="Week containing" min="1900-01-01" :max="today()">
      <button class="act" aria-label="Next week" :disabled="!!report&&report.end>=today()" @click="move(1)">→</button>
      <button class="act" @click="date=today()">This week</button>
      <strong v-if="report" class="grow">{{short(report.day)}} – {{short(report.end)}}</strong>
      <label>Deep work
        <select v-model.number="minimum"><option v-for="n in [25,45,60]" :key="n" :value="n">{{n}}+ min</option></select>
      </label>
      <button class="act" @click="load" :disabled="loading||!date">Refresh</button>
    </header>
    <p v-if="loading" role="status">Grouping local observations…</p>
    <p v-else-if="error" role="alert">{{error}}</p>
    <p v-else-if="!date">Choose a date to view its week.</p>
    <template v-if="report&&current">
      <p v-if="!current.sampled" class="panel">No elapsed automatic samples for this week. Choose an earlier date or check <RouterLink class="text-accent" to="/dashboard/settings?section=screens">Screen privacy</RouterLink>.</p>
      <div class="cards">
        <article class="panel"><small>Productive time</small><strong>{{duration(current.productive)}}</strong><small>{{duration(current.sampled)}} sampled across {{current.days}} days</small></article>
        <article class="panel"><small>Deep work</small><strong>{{duration(current.deep)}}</strong><small>{{report.deep.length}} sustained sessions</small></article>
        <article class="panel"><small>Context switches</small><strong>{{current.switches}}</strong><small>{{switchRate(current)}} per sampled work hour</small></article>
        <article class="panel"><small>Confirmed distractions</small><strong>{{duration(current.off)}}</strong><small>{{report.distractions.length}} episodes</small></article>
      </div>
      <article class="panel stack">
        <div class="flex items-center flex-wrap gap-3"><h2 class="grow">Most productive hours</h2><span v-for="h in best" :key="h.i">{{clock(h.i)}} · {{duration(h.productive)}}</span></div>
        <div class="hours">
          <button v-for="(h,i) in report.hours" :key="i" :title="clock(i)+' · '+summary(h)" :aria-label="clock(i)+' · '+summary(h)" :aria-pressed="i===selectedHour" @click="selectedHour=i">
            <span class="column"><i v-for="key in segments" :key="key" :class="key" :style="{height:100*h[key]/peak+'%'}"></i></span>
            <small>{{clock(i).slice(0,2)}}</small>
          </button>
        </div>
        <div class="flex flex-wrap items-center gap-3" v-if="hour">
          <strong>{{clock(selectedHour)}}</strong>
          <small v-for="key in segments" :key="key"><i class="dot" :class="key"></i>{{labels[key]}} · {{duration(hour[key])}}</small>
        </div>
        <small>Choose an hour to see its totals across this week. Missing samples contribute no time.</small>
      </article>
      <div class="pair">
        <article class="panel stack">
          <h2>Application usage</h2>
          <p v-if="!report.apps.length">No application samples.</p>
          <div v-for="a in report.apps.slice(0,7)" :key="a.name" class="row">
            <span>{{a.name||'Unknown app'}}</span><span>{{duration(a.sampled)}} · {{percent(a.sampled,current.sampled)}}</span>
            <div class="bar" :title="summary(a)"><i v-for="k in segments" :key="k" :class="k" :style="{width:100*a[k]/current.sampled+'%'}"></i></div>
          </div>
          <details v-if="report.apps.length>7"><summary>Other applications ({{report.apps.length-7}})</summary>
            <p v-for="a in report.apps.slice(7)" :key="a.name">{{a.name}} · {{duration(a.sampled)}}</p>
          </details>
        </article>
        <article class="panel stack">
          <h2>Quarter comparison</h2>
          <div v-for="(q,i) in report.blocks" :key="i" class="row">
            <strong>{{i===4?'Outside quarters':'Q'+(i+1)}}</strong>
            <span>{{duration(q.productive)}} / {{duration(q.sampled)}} · {{percent(q.productive,q.sampled)}}</span>
            <div class="bar" :title="summary(q)"><i v-for="k in segments" :key="k" :class="k" :style="{width:100*q[k]/(q.sampled||1)+'%'}"></i></div>
          </div>
          <small>Productive versus sampled time using current weekday and weekend templates.</small>
        </article>
        <article class="panel stack">
          <h2>Four-week trend</h2>
          <div v-for="w in report.weeks" :key="w.day" class="row">
            <button class="text-accent text-left" @click="date=w.day">{{short(w.day)}} · {{w.days}} days</button>
            <span>{{duration(w.productive)}} · {{percent(w.productive,w.sampled)}}</span>
            <div class="bar" :title="summary(w)"><i v-for="k in segments" :key="k" :class="k" :style="{width:100*w[k]/(w.sampled||1)+'%'}"></i></div>
            <small>{{duration(w.deep)}} deep work · {{w.switches}} switches</small>
          </div>
        </article>
        <article class="panel stack">
          <h2>Daily activity</h2>
          <RouterLink v-for="d in report.daily" :key="d.day" :to="account(d.day)" class="row">
            <span class="text-accent">{{short(d.day)}} →</span>
            <span>{{d.sampled?duration(d.productive)+' productive · '+d.switches+' switches':'No samples'}}</span>
            <div class="bar" :title="summary(d)"><i v-for="k in segments" :key="k" :class="k" :style="{width:100*d[k]/(d.sampled||1)+'%'}"></i></div>
          </RouterLink>
        </article>
        <article class="panel stack">
          <h2>Deep-work sessions</h2>
          <p v-if="!report.deep.length">No continuous productive sessions reached {{minimum}} minutes.</p>
          <div class="records">
            <RouterLink v-for="s in report.deep" :key="s.id" :to="frame(s.id)" class="row">
              <strong>{{s.title}}</strong><span class="text-accent">{{duration(s.minutes)}} →</span>
              <small>{{short(s.day)}} · {{s.start}} – {{s.end}}</small>
            </RouterLink>
          </div>
        </article>
        <article class="panel stack">
          <h2>Distraction patterns</h2>
          <p v-if="distraction">Most confirmed time in {{distraction.name}} · {{duration(distraction.off)}}</p>
          <p v-else>No confirmed distractions. Review observations in Accountability to classify them.</p>
          <div class="records">
            <RouterLink v-for="s in report.distractions" :key="s.id" :to="frame(s.id)" class="row">
              <span>{{short(s.day)}} · {{s.start}} · {{s.app}}</span><span class="text-accent">{{duration(s.minutes)}} →</span>
            </RouterLink>
          </div>
        </article>
      </div>
      <article class="panel stack">
        <h2>Task duration · observed vs estimated</h2>
        <small>Only time linked to a specific task counts. Estimates use the assigned quarter override or the task duration. No observed time means there is no match.</small>
        <p v-if="!report.tasks.length">No tasks planned for these dates.</p>
        <RouterLink v-for="(t,i) in report.tasks" :key="i" class="task" :to="account(t.day)">
          <span>{{t.title}} <small>{{t.complete?'· Completed':'· Open'}}</small></span>
          <progress class="progress-track" :aria-label="t.title" :max="Math.max(t.minutes,t.estimate||1)" :value="t.minutes"></progress>
          <span>{{t.minutes?duration(t.minutes):'No match'}} / {{t.estimate?duration(t.estimate):'No estimate'}}</span>
          <small class="text-accent">{{!t.minutes||!t.estimate?'Review':t.minutes===t.estimate?'On estimate':duration(Math.abs(t.minutes-t.estimate))+(t.minutes>t.estimate?' over':' under')}} →</small>
        </RouterLink>
      </article>
      <details class="panel"><summary>How these estimates work</summary>
        <div class="stack mt-3">
          <p>Automatic captures represent up to five minutes each. Simultaneous monitors count once. Reviews take priority, followed by the focused display. Unresolved time is separate from confirmed distraction.</p>
          <p>Productive time includes plan matches and work you marked productive. Deep work requires consecutive productive samples with the same plan, topic or application. Gaps, idle time, breaks and day boundaries end a session.</p>
          <p>A switch is a change of plan, topic or fallback application between adjacent work samples. App usage is estimated from the selected display. Screen content cannot establish attention.</p>
          <p>Weekly totals include only observed time. Partial weeks can differ in coverage. Reports use saved plans where available and live records otherwise. These calculations stay on this computer.</p>
        </div>
      </details>
    </template>
  </section>
</template>
<style scoped>
.behavior{font-variant-numeric:tabular-nums;min-width:0}
.behavior header :is(input,select){width:auto;max-width:100%;margin:0}
.cards,.pair{display:grid;gap:var(--gap);grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr))}
.pair{grid-template-columns:repeat(2,minmax(0,1fr))}
.cards article,.stack,.records{display:grid;gap:12px;align-content:start;grid-template-columns:minmax(0,1fr)}
.cards strong{font:500 1.9rem var(--display);color:var(--color-accent)}
.hours{display:grid;grid-template-columns:repeat(24,minmax(0,1fr));gap:clamp(2px,.45vw,9px)}
.hours button{display:grid;gap:6px;min-width:0;text-align:center}
.hours button[aria-pressed=true] .column,.hours button:hover .column{outline:2px solid var(--color-accent);outline-offset:2px}
.column,.bar{display:flex;overflow:hidden;background:var(--control);border-radius:999px}
.column{height:140px;flex-direction:column-reverse;border-radius:6px}
.bar{height:8px;grid-column:1/-1}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px}
.productive{background:var(--color-accent)}.off{background:#e88965}.idle{background:#84909c}.rest{background:#67bca8}.unknown{background:#9883c2}
.row,.task{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:7px;overflow-wrap:anywhere}
.row small{grid-column:1/-1}
.task{grid-template-columns:minmax(0,2fr) minmax(0,1fr) minmax(0,1fr) 8rem;border-top:1px solid var(--divider);padding-top:10px}
.records{max-height:20rem;overflow:auto}
summary{cursor:pointer;color:var(--color-accent)}
@media(max-width:850px){.pair{grid-template-columns:minmax(0,1fr)}.hours button:not(:nth-child(4n+1)) small{visibility:hidden}.task{grid-template-columns:repeat(2,minmax(0,1fr))}.row{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
</style>
