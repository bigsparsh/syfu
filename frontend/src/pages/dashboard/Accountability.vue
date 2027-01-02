<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { handle } from '../../lib/pointsApi'
import { today, useWorkspace } from '../../lib/workspace'

type State='productive'|'break'|'aligned'|'off'|'unknown'|'exclude'
type Counts=Record<State,number>
type Plan={complete:boolean;planned:number;actual:number;id:string;title:string;kind:string;hours:string[];hits:number}
type Sample={role:string|null;idle:number|null;id:string;time:string;display:string;app:string;manual:boolean;summary:string;state:State;key:string;reason:string;confidence:string;decision:string;target:string}
type Day={frozen:boolean;adherent:number;day:string;minutes:Counts & {planned:number;missing:number};plans:Plan[];evidence:Sample[]}
type Report={reliable:number;snapshotWarning:string;observed:number;confidence:number|null;reason:string;metrics:{name:string;weight:number;value:number|null;detail:string}[];enabled:boolean;counts:Counts;score:number|null;days:Day[]}
const route=useRoute(), router=useRouter()
const date=ref(typeof route.query.day==='string' && /^\d{4}-\d{2}-\d{2}$/.test(route.query.day)?route.query.day:today())
const week=ref(route.query.period==='week')
const report=ref<Report>()
const error=ref(''),busy=ref(false),filter=ref(''),page=ref(0)
const labels:Record<State,string>={aligned:'Aligned',productive:'Productive, unplanned',break:'Planned break',off:'Confirmed distraction',unknown:'Unresolved',exclude:'Excluded'}
const states:State[]=['aligned','productive','break','off','unknown','exclude']
const base='/api/desktop/screens/accountability'
const rows=computed(()=>report.value?.days.slice().reverse().flatMap(d=>d.evidence.filter(e=>!filter.value||e.state===filter.value).map(e=>({e,d})))||[])
const minutes=computed(()=>{
  const m={productive:0,break:0,planned:0,aligned:0,off:0,unknown:0,missing:0,exclude:0}
  for(const d of report.value?.days||[])for(const k of Object.keys(m) as (keyof typeof m)[])m[k]+=d.minutes[k]
  return m
})
const eligible=computed(()=>minutes.value.planned-minutes.value.exclude-minutes.value.break)
const coverage=computed(()=>eligible.value?Math.round(100*(eligible.value-minutes.value.missing)/eligible.value):null)
const range=computed(()=>report.value?.days.map(d=>d.day).filter((_,i,a)=>i===0||i===a.length-1).join(' – '))
const time=(m:number)=>m<60?m+' min':Math.floor(m/60)+'h '+m%60+'m'
let request=0,timer=0
async function load(){
  if(!date.value)return
  const id=++request
  try{
    const data=await handle<Report>(await fetch(base+'?day='+encodeURIComponent(date.value)+'&week='+week.value,{cache:'no-store'}))
    if(id!==request)return
    report.value=data
    page.value=Math.min(page.value,Math.max(0,Math.ceil(rows.value.length/20)-1))
    error.value=''
  }catch(e){if(id===request){error.value=String(e);report.value=undefined}}
}
async function save(path:string,body?:unknown){
  busy.value=true
  try{
    await handle(await fetch(base+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}))
    await load()
  }catch(e){error.value=String(e);await loadAfterError()}
  finally{busy.value=false}
}
async function loadAfterError(){
  const reason=error.value
  await load()
  error.value=reason
}
function correct(e:Sample,event:Event){
  const select=event.target as HTMLSelectElement
  const value=select.value
  select.value=e.target||e.decision
  const link=value.includes(':')
  void save('/review',{capture:e.id,decision:link?'aligned':value,target:link?value:''})
}
function move(direction:number){
  const d=new Date(date.value+'T12:00:00Z')
  d.setUTCDate(d.getUTCDate()+direction*(week.value?7:1))
  date.value=d.toISOString().slice(0,10)
}
function refresh(){if(!busy.value && !document.hidden && document.activeElement?.tagName!=='SELECT')void load()}
useWorkspace(load)
watch([date,week],()=>{
  report.value=undefined
  request++
  page.value=0
  if(!date.value)return
  void router.replace({query:{...route.query,day:date.value,period:week.value?'week':'day'}})
  void load()
})
watch(filter,()=>{page.value=0})
onMounted(()=>{timer=window.setInterval(refresh,30000);window.addEventListener('focus',refresh)})
onUnmounted(()=>{request++;window.clearInterval(timer);window.removeEventListener('focus',refresh)})
</script>

<template>
  <section class="page-grid accountability">
    <header class="flex items-center flex-wrap gap-2">
      <button class="act" :class="{primary:!week}" @click="week=false">Day</button>
      <button class="act" :class="{primary:week}" @click="week=true">Week</button>
      <button class="act" :disabled="!date" aria-label="Previous period" @click="move(-1)">←</button>
      <input type="date" class="period" aria-label="Report date" v-model="date" min="1900-01-01" max="9998-12-31">
      <button class="act" :disabled="!date" aria-label="Next period" @click="move(1)">→</button>
      <button class="act" @click="date=today()">Today</button>
      <button class="act" :disabled="busy" @click="load()">Refresh</button>
      <button v-if="report" class="act ml-auto" :class="{primary:!report.enabled}" :disabled="busy" @click="save('/scoring?enabled='+!report.enabled)">{{report.enabled?'Pause scoring':'Enable scoring'}}</button>
    </header>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-if="!date">Choose a report date.</p>
    <template v-else-if="report">
      <div class="stats">
        <article class="panel">
          <h2>Accountability</h2>
          <strong>{{!report.enabled?'Preview':report.score===null?'—':report.score+'%'}}</strong>
          <progress v-if="report.score!==null" class="progress-track" max="100" :value="report.score" aria-label="Accountability score"></progress>
          <p>{{report.counts.aligned}} aligned · {{report.counts.off}} distractions</p>
          <small v-if="report.reason">{{report.reason}}</small>
        </article>
        <article class="panel">
          <h2>Evidence classified</h2>
          <strong>{{report.confidence===null?'—':report.confidence+'%'}}</strong>
          <p>{{report.reliable}} of {{report.observed}} automatic work samples reviewed or high confidence</p>
          <small>{{report.counts.unknown}} unresolved · {{report.counts.exclude}} excluded</small>
        </article>
        <article class="panel">
          <h2>Timetable coverage</h2>
          <strong>{{coverage===null?'—':coverage+'%'}}</strong>
          <p>{{time(minutes.planned)}} elapsed across planned windows</p>
          <small>{{time(minutes.missing)}} without samples · {{time(minutes.exclude)}} excluded</small>
        </article>
      </div>
      <p v-if="report.snapshotWarning" role="alert">{{report.snapshotWarning}}</p>
      <section class="panel grid gap-3">
        <h2>Score breakdown</h2>
        <div class="metrics">
          <article v-for="m in report.metrics" :key="m.name" class="grid gap-2 content-start">
            <small>{{m.name}} · {{m.weight}}% weight</small>
            <strong>{{m.value===null?'—':m.value+'%'}}</strong>
            <progress class="progress-track" :aria-label="m.name" max="100" :value="m.value??0"></progress>
            <small>{{m.detail}}</small>
          </article>
        </div>
        <small>Preview metrics use available evidence. Available metrics are weighted proportionally. Agenda progress measures the share of agendas with matched time.</small>
      </section>
      <section class="panel grid gap-3">
        <h2>Scheduled time · {{range}}</h2>
        <div class="flex flex-wrap gap-4">
          <span v-for="state in states" :key="state">{{labels[state]}} · {{time(minutes[state])}}</span>
        </div>
        <div v-for="d in report.days" :key="d.day" class="day">
          <span>{{d.day}}</span>
          <div class="bar" :aria-label="'Estimated aligned time '+time(d.minutes.aligned)">
            <template v-if="d.minutes.planned">
              <span v-for="state in states" :key="state" :class="state" :style="{width:(100*d.minutes[state]/d.minutes.planned)+'%'}" :title="labels[state]+' · '+time(d.minutes[state])"></span>
            </template>
          </div>
          <small>{{d.minutes.planned?time(d.minutes.aligned)+' aligned / '+time(d.minutes.planned):'No elapsed slots'}}</small>
        </div>
        <details>
          <summary>How scoring and privacy work</summary>
          <div class="grid gap-2 mt-3">
            <p>The score requires three automatic work samples, at least 50% classified evidence and 50% coverage when planned time has elapsed. Unresolved observations reduce alignment. Planned breaks and exclusions are neutral. Productive unplanned work can count toward focus. Confirmed distractions reduce alignment and focus.</p>
            <p>Local matching compares summary terms with titles, descriptions and points. It needs a title match plus another shared term or a distinctive term inside a scheduled window. Related topics can suggest a plan, such as coding practice for interview preparation. Topic suggestions alone and tied matches stay unresolved. Each capture period counts once. Your decisions take precedence, then the focused monitor. Idle observations remain unresolved until reviewed.</p>
            <p>Time estimates use up to five minutes per automatic sample in fixed slots and assigned quarter windows. Schedule credit requires matching the specific plan during its window. Overlapping slots and simultaneous displays count once. Conflicting display results leave time unresolved. Individual screenshots remain available for review. Manual captures and missing samples add no estimated time. Task execution uses recorded completions. Screen activity cannot establish completion.</p>
            <p>Enabling scoring saves the latest plan for each captured day in the encrypted archive. Past days without snapshots use current records. Two matching earlier reviews of the same app and observation can suggest a link for confirmation. Agendas apply from creation to the end of their calendar week, month or year. Scoring resets on restart. Corrections remain in the encrypted archive until reset or the image is deleted. Nothing here is sent to Gemini or written to your tasks.</p>
          </div>
        </details>
      </section>
      <section class="panel grid gap-3">
        <h2>Plans and matches</h2>
        <p v-if="!report.days.some(d=>d.plans.length)">No dated tasks, agendas, quarter goals or timetable slots for this period.</p>
        <details v-for="d in report.days.filter(d=>d.plans.length)" :key="d.day" :open="!week">
          <summary>{{d.day}} · {{d.plans.length}} plans · {{d.frozen?'Saved snapshot':'Live records'}}</summary>
          <div class="plan" v-for="plan in d.plans" :key="plan.id">
            <small>{{plan.kind}}</small><span>{{plan.title}} <small>{{plan.hours.join(', ')}}</small></span>
            <span>{{time(plan.actual)}} observed · {{plan.planned?time(plan.planned)+' planned':'No time budget'}}<small class="block">{{plan.hits}} matches {{plan.kind==='Task'?(plan.complete?' · Completed':' · Open'):''}}</small></span>
          </div>
        </details>
      </section>
      <section class="panel grid gap-3">
        <header class="flex flex-wrap gap-3 items-center">
          <h2 class="grow">Review evidence · {{rows.length}}</h2>
          <select class="period" v-model="filter" aria-label="Filter evidence">
            <option value="">All samples</option>
            <option v-for="s in states" :key="s" :value="s">{{labels[s]}}</option>
          </select>
          <RouterLink class="act" to="/dashboard/memory?tab=screens">Screen context</RouterLink>
        </header>
        <p v-if="!rows.length">{{filter?'No samples match this filter.':'No screenshots in this period. Choose another date or set up capture in Screen privacy.'}}</p>
        <article v-for="{e,d} in rows.slice(page*20,page*20+20)" :key="e.id" class="sample">
          <div>
            <small>{{d.day}} · {{e.time}} {{e.manual?'· Manual':''}}</small>
            <p>{{e.app}} · {{e.display}} {{e.role ? " · "+e.role : ""}} {{e.idle ? " · Idle" : ""}}</p>
            <RouterLink class="text-accent" :to="{path:'/dashboard/timeline',query:{evidence:e.id}}">View screenshot →</RouterLink>
          </div>
          <div class="grid gap-1">
            <strong>{{labels[e.state]}} {{e.key?' · '+d.plans.find(p=>p.id===e.key)?.title:''}}</strong>
            <p>{{e.summary||'No summary yet'}}</p>
            <small>{{e.confidence==='Manual'?'Reviewed':'Confidence · '+e.confidence}} · {{e.reason}}</small>
          </div>
          <label>Review decision
            <select :value="e.target||e.decision" :disabled="busy" @change="correct(e,$event)">
              <option value="auto">Use automatic match</option>
              <option value="aligned">Confirm aligned</option>
              <option value="productive">Productive unplanned work</option>
              <option value="break">Planned break</option>
              <option value="off">Confirm distraction</option>
              <option value="unknown">Mark unresolved</option>
              <option value="exclude">Exclude from score</option>
              <option v-if="e.target&&!d.plans.some(p=>p.id===e.target)" :value="e.target">Plan no longer available</option>
              <optgroup label="Link to a plan" v-if="d.plans.length">
                <option v-for="p in d.plans" :key="p.id" :value="p.id">{{p.kind}} · {{p.title}}</option>
              </optgroup>
            </select>
          </label>
        </article>
        <div v-if="rows.length>20" class="flex gap-3 items-center">
          <button class="act" :disabled="!page" @click="page--">Previous</button>
          {{page+1}} / {{Math.ceil(rows.length/20)}}
          <button class="act" :disabled="(page+1)*20>=rows.length" @click="page++">Next</button>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.accountability .period{width:min(100%,11rem)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,245px),1fr));gap:var(--gap)}
.stats article{display:grid;gap:10px;align-content:start}
.stats strong{font:500 2.2rem var(--display);color:var(--color-accent)}
.day,.plan,.sample{display:grid;align-items:center;gap:12px;overflow-wrap:anywhere}
.day{grid-template-columns:7rem 1fr 13rem;font-variant-numeric:tabular-nums}
.bar{display:flex;height:10px;border-radius:999px;overflow:hidden;background:var(--divider)}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,165px),1fr));gap:var(--gap)}
.metrics strong{font-size:1.5rem}
.productive{background:#4cae91}.break{background:#88abd9}
.aligned{background:var(--color-accent)}.off{background:#e88965}.unknown{background:#85899a}.exclude{background:#60606a}
.plan,.sample{border-top:1px solid var(--divider);padding-top:12px;margin-top:8px}
.plan{grid-template-columns:5rem 1fr auto}
.sample{grid-template-columns:minmax(0,1fr) minmax(0,2fr) minmax(0,15rem)}
.sample select{width:100%;min-width:0}
summary{cursor:pointer;color:var(--color-accent)}
@media(max-width:900px){.sample,.day{grid-template-columns:1fr}.plan{grid-template-columns:1fr auto}.plan small:first-child{grid-column:1/-1}}
</style>
