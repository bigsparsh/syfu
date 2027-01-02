<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { handle } from '../../lib/pointsApi'
import { today } from '../../lib/workspace'

type Period='day'|'week'|'month'
type Result={
  first:string;last:string;period:Period;tool:string;answer:string;evidence:string[]
  sampled:number;work:number;unknown:number;days:number;frozen:number
  activities:{name:string;minutes:number;id:string}[]
  completed:{title:string;day:string}[]
  delayed:{title:string;due:string;minutes:number}[]
  quarters:{name:string;work:number;total:number;off:number;idle:number;unknown:number}[]
  history:{day:string;work:number;sampled:number}[]
}
const emit=defineEmits<{navigate:[]}>()
const periods:Period[]=['day','week','month']
const tools:Record<string,string>={recap:'Activity recap',time:'Time by activity',quarter:'Quarter patterns',delayed:'Overdue tasks',plan:'Tomorrow’s draft'}
const examples=['What did I accomplish yesterday?','How much time did I spend developing SYFU this week?','Why am I missing my Q2 goals this month?','Which tasks am I putting off?','Plan tomorrow based on my recent habits']
const access=ref<boolean>(),busy=ref(false),error=ref(''),question=ref(''),asked=ref('')
const report=ref<Result>(),day=ref(today()),period=ref<Period>('week')
const base='/api/desktop/screens/insights'
const duration=(n:number)=>n>=60?Math.floor(n/60)+'h'+(n%60?' '+n%60+'m':''):n+' min'
const timeline=(id:string)=>({path:'/dashboard/timeline',query:{evidence:id}})
const account=(day:string)=>({path:'/dashboard/analytics',query:{tab:'accountability',day}})
const peak=computed(()=>Math.max(1,...(report.value?.history.map(d=>d.sampled)??[])))
let version=0
function clear(){
  version++
  report.value=undefined
  question.value=asked.value=error.value=''
  busy.value=false
}
async function permission(enabled?:boolean){
  if(enabled===true&&!confirm('Allow the local memory assistant to read summarized activity, planner records and review decisions until you revoke access or restart SYFU? No screenshots or OCR text are shared with chat.'))return
  clear()
  const id=version
  busy.value=true
  try{
    const result=await handle<{enabled:boolean}>(await fetch(base+'/access'+(enabled===undefined?'':'?enabled='+enabled),{method:enabled===undefined?'GET':'POST',cache:'no-store'}))
    if(id!==version)return
    access.value=result.enabled
    if(result.enabled)await ask('')
  }catch(e){if(id===version)error.value=String(e)}
  finally{if(id===version)busy.value=false}
}
async function ask(text:string){
  if(!access.value||!day.value)return
  const id=++version
  busy.value=true
  report.value=undefined
  error.value=''
  asked.value=text.trim()
  try{
    const response=await fetch(base,{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({day:day.value,period:period.value,question:asked.value})})
    if(id!==version)return
    if(response.status===403){access.value=false;clear();return}
    const result=await handle<Result>(response)
    if(id!==version)return
    report.value=result
    question.value=''
    if(result.tool!=='plan')period.value=result.period
    if(asked.value&&result.tool!=='plan')day.value=result.first
  }catch(e){if(id===version)error.value=String(e)}
  finally{if(id===version)busy.value=false}
}
function select(p:Period){
  period.value=p
  if(!day.value)day.value=today()
  void ask('')
}
onMounted(()=>void permission())
onUnmounted(clear)
</script>
<template>
  <section class="insights grid gap-4">
    <article class="panel grid gap-3">
      <div class="flex gap-2 flex-wrap items-center">
        <h2 class="grow">Intelligent memory</h2>
        <small>Local only · {{access?'Enabled for this session':'Access off'}}</small>
        <button class="act" :class="{primary:!access}" :disabled="access===undefined&&!error" @click="permission(access===undefined?undefined:!access)">
          {{access===undefined?'Retry':access?'Revoke access':'Enable for this session'}}
        </button>
      </div>
      <p>Ask about activity and plans without adding questions or replies to saved chats. Local tools combine screen summaries and reviews with planner records. An unfamiliar question may go to local Qwen for routing. Nothing here goes to cloud chat.</p>
      <small>Access applies to Memory and Chat → Ask memory. Restarting SYFU turns it off. Revoke access to clear this view. Your source records remain unchanged.</small>
      <p v-if="error" role="alert">{{error}}</p>
    </article>
    <article class="panel grid gap-3">
      <div class="flex flex-wrap items-center gap-2">
        <button v-for="p in periods" :key="p" class="act capitalize" :class="{primary:period===p}" :disabled="!access||busy" @click="select(p)">{{p}}</button>
        <input type="date" v-model="day" aria-label="Date within period" :max="today()" min="1900-01-01" :disabled="!access||busy" @change="ask('')">
        <button class="act" :disabled="!access||busy" @click="day=today();ask('')">Current period</button>
        <button class="act" :disabled="!access||busy||!day" @click="ask('')">Refresh</button>
      </div>
      <form class="ask" @submit.prevent="ask(question)">
        <input aria-label="Ask local memory" v-model="question" maxlength="400" autocomplete="off" spellcheck="false" :disabled="!access||busy" placeholder="Ask about your work, habits or tomorrow’s plan">
        <button class="act primary" :disabled="!access||busy||!question.trim()||!day">Ask memory</button>
      </form>
      <div class="flex flex-wrap gap-2">
        <button class="act example" v-for="q in examples" :key="q" :disabled="!access||busy||!day" @click="ask(q)">{{q}}</button>
      </div>
      <p v-if="busy" role="status">Reading local records…</p>
      <template v-if="report">
        <div class="answer grid gap-2" aria-live="polite">
          <small>{{tools[report.tool]}} · {{report.first}}<template v-if="report.first!==report.last"> – {{report.last}}</template></small>
          <strong v-if="asked">{{asked}}</strong>
          <p class="whitespace-pre-wrap">{{report.answer}}</p>
          <div class="flex gap-3 flex-wrap">
            <RouterLink v-for="(id,i) in report.evidence" :key="id" :to="timeline(id)" @click="emit('navigate')">Evidence {{i+1}} →</RouterLink>
          </div>
        </div>
      </template>
    </article>
    <template v-if="report">
      <div class="stats">
        <article v-for="entry in [{label:'Tasks completed',value:report.completed.length},{label:'Productive estimate',value:duration(report.work)},{label:'Sampled time',value:duration(report.sampled)},{label:'Unresolved',value:duration(report.unknown)}]" :key="entry.label" class="panel grid gap-2">
          <small>{{entry.label}}</small><strong>{{entry.value}}</strong>
        </article>
      </div>
      <article class="panel grid gap-3">
        <h2>Activity over {{report.days}} sampled days</h2>
        <div v-if="report.history.length" class="chart">
          <RouterLink v-for="d in report.history" :key="d.day" :to="account(d.day)" @click="emit('navigate')" :title="d.day+' · '+duration(d.work)+' productive / '+duration(d.sampled)+' sampled'">
            <span :style="{height:100*d.sampled/peak+'%'}"><i :style="{height:100*d.work/d.sampled+'%'}"></i></span><small>{{d.day.slice(-2)}}</small>
          </RouterLink>
        </div>
        <small>Accent bars show matched or confirmed productive minutes within sampled time. Select a day for its evidence. {{report.frozen}} days use saved plans. Other days use live records. Missing dates add no time.</small>
      </article>
      <div class="pair">
        <article class="panel stack">
          <h2>Activities</h2>
          <p v-if="!report.activities.length">No attributed productive time.</p>
          <RouterLink class="line" v-for="a in report.activities" :key="a.id" :to="timeline(a.id)" @click="emit('navigate')"><span>{{a.name}}</span><span>{{duration(a.minutes)}} →</span></RouterLink>
        </article>
        <article class="panel stack">
          <h2>Quarter patterns</h2>
          <div v-for="q in report.quarters" :key="q.name" class="grid gap-1">
            <div class="line"><strong>{{q.name}}</strong><small>{{duration(q.work)}} productive / {{duration(q.total)}} sampled</small></div>
            <progress class="progress-track" :aria-label="q.name" :max="q.total||1" :value="q.work"></progress>
          </div>
          <small>Based on current weekday and weekend quarter hours.</small>
        </article>
        <article class="panel stack">
          <h2>Recorded completions</h2>
          <p v-if="!report.completed.length">No completion timestamps in this period.</p>
          <div v-for="(t,i) in report.completed" :key="i" class="line"><span>{{t.title}}</span><small>{{t.day}}</small></div>
        </article>
        <article class="panel stack">
          <h2>Still overdue</h2>
          <small>Open now and due by the end of this period. Time shown is linked within this period.</small>
          <p v-if="!report.delayed.length">No outstanding deadlines found.</p>
          <div v-for="(t,i) in report.delayed" :key="i" class="line"><span>{{t.title}} · {{t.due}}</span><small>{{duration(t.minutes)}}</small></div>
        </article>
      </div>
    </template>
  </section>
</template>
<style scoped>
.insights,.insights article,.stack{min-width:0;grid-template-columns:minmax(0,1fr);overflow-wrap:anywhere}
.insights input[type=date]{width:auto;max-width:100%;margin:0}
.ask,.line{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:12px}
.example{font-size:12px;text-align:left;white-space:normal;height:auto}
.answer{border-left:3px solid var(--color-accent);padding:12px 16px;background:var(--control);border-radius:8px}
.stats,.pair{display:grid;gap:var(--gap);grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr))}
.stats strong{font:500 1.75rem var(--display)}
.pair{grid-template-columns:repeat(auto-fit,minmax(min(100%,310px),1fr))}
.stack{display:grid;align-content:start;gap:12px;max-height:23rem;overflow:auto}
.line{border-top:1px solid var(--divider);padding-top:8px}
.insights a,.stats strong{color:var(--color-accent)}
.chart{display:flex;gap:4px;overflow-x:auto}
.chart a{display:flex;flex-direction:column;justify-content:flex-end;text-align:center;height:120px;flex:1;min-width:22px;max-width:60px}
.chart span{display:flex;align-items:end;background:var(--divider);border-radius:5px;overflow:hidden}
.chart i{width:100%;background:var(--color-accent)}
@media(max-width:540px){.ask{grid-template-columns:1fr}}
</style>
