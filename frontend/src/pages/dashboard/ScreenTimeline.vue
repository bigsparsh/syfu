<script setup lang="ts">
import { nextTick, computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { handle } from '../../lib/pointsApi'
import { useRoute } from 'vue-router'
import Filmstrip from './Filmstrip.vue'
import Icon from '../../components/Icon.vue'

type Sample = {id:string; time:string; utc:number}
type Entry = {day:string; app:string; display:string; mode:string; state:string; summary:string; items:Sample[]}
type Results = {events:Entry[]; displays:string[]; apps:string[]; pages:number; page:number; total:number; matches:number; skipped:number}
const defaults=()=>({query:'',display:'',app:'',first:'',last:'',start:'',end:'',status:'',grouped:true,oldest:false})
const filters=reactive(defaults())
const evidence=useRoute().query.evidence
if(typeof evidence==='string' && /^[a-f0-9]{32}$/.test(evidence)) filters.query=evidence
const mode=ref<'timeline'|'search'>(filters.query?'search':'timeline')
const jump=ref<{day:string;id:string}>()
function locate(day:string,id:string){
  jump.value={day,id}
  mode.value='timeline'
  document.querySelector('.workspace-content')?.scrollTo(0,0)
}
const data=ref<Results>()
const loading=ref(true), error=ref(''), message=ref(''), deleting=ref(false)
const selected=ref<string[]>([])
const viewer=ref<HTMLDialogElement>(), current=ref(0), zoom=ref(false), broken=ref(false)
const base='/api/desktop/screens'
const path='/timeline/'+crypto.randomUUID()
const labels:Record<string,string>={done:'Processed',waiting:'Queued',deferred:'Deferred',running:'Processing',failed:'Failed',incomplete:'Image missing',gap:'Skipped'}
const photos=computed(()=>data.value?.events.flatMap(entry=>entry.state==='gap'||entry.state==='incomplete'?[]:entry.items.map(item=>({item,entry})))??[])
const viewing=ref(false)
const active=computed(()=>photos.value[current.value])
const days=computed(()=> {
  const map=new Map<string,Entry[]>()
  for(const entry of data.value?.events??[]){
    if(!map.has(entry.day))map.set(entry.day,[])
    map.get(entry.day)!.push(entry)
  }
  return [...map]
})
const dayTitle=(day:string)=>new Date(day+'T12:00:00').toLocaleDateString(undefined,{weekday:'long',day:'numeric',month:'long',year:'numeric'})
const image=(id:string,thumb=false)=>base+'/image/'+id+(thumb?'?thumb=true':'')
const times=(e:Entry)=> {
  const a=e.items[0]!.time, b=e.items[e.items.length-1]!.time
  return a===b?a:[a,b].sort().join(' – ')
}
const opened=ref(false)
let closed=false, version=0, timer=0
async function post<T>(url:string,body?:unknown){
  return handle<T>(await fetch(base+url,{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}))
}
function signal(){window.dispatchEvent(new Event('screen-status'))}
function leave(){
  closed=true
  version++
  window.clearTimeout(timer)
  if(opened.value){
    opened.value=false
    void fetch(base+path+'/close',{method:'POST',keepalive:true}).then(signal).catch(()=>{})
  }
}
async function open(){
  try{
    await post(path+'/open')
    opened.value=true
    if(closed){leave();return}
    signal()
    if(mode.value==='search')await load()
    else loading.value=false
  }catch(e){error.value=String(e);loading.value=false}
}
async function load(page=0){
  if(!opened.value||closed)return
  const id=++version
  loading.value=true
  error.value=''
  try{
    const {first,last,start,end}=filters
    const result=await post<Results>(path,{...filters,first:first||null,last:last||null,start:start||null,end:end||null,page})
    if(id!==version)return
    data.value=result
    const ids=new Set(result.events.flatMap(e=>e.items.map(i=>i.id)))
    selected.value=selected.value.filter(key=>ids.has(key))
  }catch(e){if(id===version){error.value=String(e);data.value=undefined}}
  finally{if(id===version)loading.value=false}
}
watch(mode,next=>{
  if(next==='search'){jump.value=undefined;void load(data.value?.page)}
})
watch(filters,()=>{
  version++
  loading.value=true
  message.value=''
  selected.value=[]
  window.clearTimeout(timer)
  timer=window.setTimeout(()=>void load(),220)
})
onMounted(()=>{window.addEventListener('pagehide',leave);void open()})
onUnmounted(()=>{window.removeEventListener('pagehide',leave);leave()})
function dateToday(){
  const d=new Date()
  const today=new Date(Date.now()-d.getTimezoneOffset()*60000).toISOString().slice(0,10)
  filters.first=filters.last=today
}
function preview(id:string){
  const index=photos.value.findIndex(p=>p.item.id===id)
  if(index<0)return
  current.value=index
  zoom.value=broken.value=false
  viewing.value=true
  if(!viewer.value?.open)void nextTick(()=>viewer.value?.showModal())
}
function step(delta:number){
  const photo=photos.value[current.value+delta]
  if(photo)preview(photo.item.id)
}
function selectGroup(entry:Entry){
  const ids=entry.items.map(i=>i.id)
  const picked=new Set(selected.value)
  const remove=ids.every(id=>picked.has(id))
  for(const id of ids)remove?picked.delete(id):picked.add(id)
  selected.value=[...picked]
}
async function remove(keys:string[]){
  if(deleting.value||loading.value||!keys.length)return
  deleting.value=true
  error.value=message.value=''
  try{
    const check=await post<{count:number;token:string}>('/delete-preview',{scope:'selection',keys})
    if(!confirm('Permanently delete '+check.count+' selected screenshot(s), thumbnails and related observations? Daily notes will be updated. This cannot be undone.'))return
    const result=await post<{removed:number}>('/delete?token='+encodeURIComponent(check.token))
    viewer.value?.close()
    message.value='Deleted '+result.removed+' screenshot(s).'
    await load(data.value?.page)
  }catch(e){error.value=String(e)}
  finally{deleting.value=false}
}
async function reprocess(id:string){
  try{
    const result=await post<{active:boolean}>('/reprocess/'+id)
    viewer.value?.close()
    message.value=result.active?'Queued for fresh OCR. Refresh after processing.':'Queued. Start local processing in Screen context.'
    await load(data.value?.page)
  }catch(e){error.value=String(e)}
}
function turn(n:number){
  selected.value=[]
  void load(n)
  document.querySelector('.workspace-content')?.scrollTo(0,0)
}
</script>

<template>
  <section class="planner page-grid timeline">
    <div class="flex flex-wrap items-center gap-3">
      <nav class="flex gap-2 grow flex-wrap" aria-label="Screenshot views">
        <button class="act" :class="{primary:mode==='timeline'}" :aria-pressed="mode==='timeline'" @click="mode='timeline'"><Icon name="activity" :size="16"/> Timeline</button>
        <button class="act" :class="{primary:mode==='search'}" :aria-pressed="mode==='search'" @click="mode='search'"><Icon name="search" :size="16"/> Search screenshots</button>
      </nav>
      <RouterLink class="act" to="/dashboard/memory?tab=screens">Screen context</RouterLink>
      <RouterLink class="act" to="/dashboard/settings?section=screens">Screen privacy</RouterLink>
      <button v-if="mode==='search'||!opened" class="act" :disabled="loading" @click="opened?load(data?.page):open()"><Icon name="refreshCw" :size="15"/> Refresh</button>
    </div>
    <p v-if="!opened" role="status">{{error||'Opening local archive…'}}</p>
    <Filmstrip v-else-if="mode==='timeline'" :endpoint="base+path" :jump="jump"/>
    <template v-else>
    <section class="panel grid gap-3">
      <div class="filters">
        <label class="search">Search archive<input v-model="filters.query" type="search" maxlength="180" autocomplete="off" spellcheck="false" placeholder="Summary, app, date or evidence ID"></label>
        <label>Monitor<select v-model="filters.display"><option value="">All monitors</option><option v-for="id in data?.displays" :key="id" :value="id">{{id.replace(/^.*DISPLAY/i,'Display ')}}</option></select></label>
        <label>Foreground app<select v-model="filters.app"><option value="">All apps</option><option v-for="app in data?.apps" :key="app">{{app}}</option></select></label>
        <label>Show<select v-model="filters.status">
          <option value="">All activity</option><option value="done">Processed</option><option value="queued">Pending</option>
          <option value="failed">Failed</option><option value="gap">Skipped intervals</option><option value="incomplete">Missing images</option>
          <option value="manual">Manual captures</option><option value="automatic">Automatic captures</option>
        </select></label>
      </div>
      <div class="filters">
        <label>From date<input type="date" v-model="filters.first"></label>
        <label>Through date<input type="date" v-model="filters.last"></label>
        <label>From time<input type="time" v-model="filters.start"></label>
        <label>Through time<input type="time" v-model="filters.end"></label>
        <button class="act" @click="dateToday">Today</button>
        <button class="act" @click="Object.assign(filters,defaults())">Reset</button>
      </div>
      <small>Search uses saved summaries and metadata. Text visible only inside images isn't indexed. Skipped intervals use the current time zone and cover up to 30 days.</small>
    </section>
    <div class="flex items-center gap-3 flex-wrap">
      <strong class="grow" aria-live="polite">{{loading?'Searching…':data?data.matches+' of '+data.total+' screenshots · '+data.skipped+' gap records':''}}</strong>
      <label class="flex items-center gap-2"><input type="checkbox" v-model="filters.grouped">Group repeats</label>
      <button class="act" @click="filters.oldest=!filters.oldest">{{filters.oldest?'Oldest first ↑':'Newest first ↓'}}</button>
      <template v-if="selected.length">
        <button class="act" @click="selected=[]">Clear selection</button>
        <button class="act danger" :disabled="deleting||loading||selected.length>512" @click="remove(selected)">Delete {{selected.length}} selected</button>
      </template>
    </div>
    <p v-if="selected.length>512">Select up to 512 images at a time.</p>
    <p role="alert" v-if="error">{{error}}</p><p role="status" v-if="message">{{message}}</p>
    <section v-if="!loading&&data&&!days.length" class="panel grid gap-3 justify-items-start">
      <h2>{{data.total?'No matching activity':'No screenshots yet'}}</h2>
      <button v-if="data.total" class="act" @click="Object.assign(filters,defaults())">Clear filters</button>
      <RouterLink v-else class="act primary" to="/dashboard/settings?section=screens">Set up capture</RouterLink>
    </section>
    <section v-for="[day,entries] in days" :key="day" class="grid gap-3">
      <h2>{{dayTitle(day)}}</h2>
      <div class="shots">
        <article v-for="entry in entries" :key="entry.items[0]!.id||entry.items[0]!.utc+entry.display" class="shot" :class="{gap:entry.state==='gap'}">
          <div class="flex items-center gap-2 flex-wrap">
            <time class="grow tabular-nums text-accent">{{times(entry)}}</time>
            <small>{{labels[entry.state]||entry.state}}</small>
            <input v-if="entry.state!=='gap'" type="checkbox" :aria-label="'Select '+entry.items.length+' at '+times(entry)" :checked="entry.items.every(i=>selected.includes(i.id))" @change="selectGroup(entry)">
          </div>
          <button v-if="entry.state!=='gap'&&entry.state!=='incomplete'" class="pic" @click="preview(entry.items[0]!.id)">
            <img loading="lazy" :src="image(entry.items[0]!.id,true)" :alt="'Open '+entry.app+' screenshot at '+times(entry)" draggable="false">
            <span v-if="entry.items.length>1">{{entry.items.length}} frames</span>
          </button>
          <div v-else class="placeholder">{{entry.state==='gap'?'Skipped interval':'Unavailable'}}</div>
          <header class="meta"><strong :title="entry.app">{{entry.app||labels[entry.state]}}</strong>
            <small>{{entry.display.replace(/^.*DISPLAY/i,'Display ')}}</small></header>
          <p :title="entry.summary">{{entry.summary || (entry.state==='failed'?'Requeue this image in Screen context.':entry.state==='incomplete'?'Original or thumbnail unavailable.':'Awaiting local processing.')}}</p>
          <footer class="meta">
            <button v-if="entry.items[0]?.id" class="text-accent text-sm" @click="locate(day,entry.items[0].id)">Show on timeline →</button>
            <small v-else>{{entry.items.length}} skipped</small>
            <select v-if="entry.items.length>1 && entry.state!=='gap' && entry.state!=='incomplete'" aria-label="View individual frames" @change="preview(($event.target as HTMLSelectElement).value);($event.target as HTMLSelectElement).value=''">
              <option value="">Frames</option>
              <option v-for="item in entry.items" :key="item.id" :value="item.id">{{item.time}}</option>
            </select>
            <small v-else>{{entry.mode}}</small>
          </footer>
        </article>
      </div>
    </section>
    <nav v-if="data && data.pages>1" aria-label="Timeline pages" class="flex items-center justify-center gap-3">
      <button class="act" :disabled="loading||!data.page" @click="turn(data.page-1)">Previous</button>
      {{data.page+1}} / {{data.pages}}
      <button class="act" :disabled="loading||data.page+1>=data.pages" @click="turn(data.page+1)">Next</button>
    </nav>
    <dialog ref="viewer" class="planner lightbox" aria-label="Full screenshot" @keydown.left.prevent="step(-1)" @keydown.right.prevent="step(1)" @close="viewing=false">
      <template v-if="active && viewing">
        <div class="flex flex-wrap gap-2 items-center">
          <strong class="grow">{{active.entry.display}} · {{active.entry.app}} · {{active.entry.day}} · {{active.item.time}}</strong>
          <button class="act" :disabled="current===0" @click="step(-1)">← Previous</button>
          <span>{{current+1}} / {{photos.length}}</span>
          <button class="act" :disabled="current===photos.length-1" @click="step(1)">Next →</button>
          <button class="act" @click="zoom=!zoom">{{zoom?'Fit':'100%'}}</button>
          <button class="act" autofocus @click="viewer?.close()">Close</button>
        </div>
        <div class="stage">
          <p v-if="broken" role="alert">Image unavailable. Close and refresh the archive.</p>
          <img v-else :key="active.item.id" :class="{zoom}" :src="image(active.item.id)" :alt="active.entry.app+' at '+active.item.time" @error="broken=true" draggable="false">
        </div>
        <div class="flex items-center flex-wrap gap-2"><p class="grow">{{active.entry.summary||labels[active.entry.state]}}</p>
          <button class="act" :disabled="active.entry.state==='running'" @click="reprocess(active.item.id)">Reprocess OCR</button>
          <button class="act danger" :disabled="deleting" @click="remove([active.item.id])">Delete this frame</button>
        </div>
        <p v-if="error" role="alert">{{error}}</p>
      </template>
    </dialog>
    </template>
  </section>
</template>

<style scoped>
.filters{display:flex;flex-wrap:wrap;align-items:end;gap:12px}
.filters label{display:grid;gap:6px;width:min(100%,12rem)}
.filters .search{width:min(100%,24rem)}
.filters :is(input,select){min-width:0;width:100%}
.shots{display:grid;gap:var(--gap);grid-template-columns:repeat(auto-fill,minmax(min(100%,295px),1fr));grid-auto-rows:1fr;align-items:stretch}
.shot{display:grid;grid-template-columns:minmax(0,1fr);grid-template-rows:24px auto 24px 63px 34px;gap:10px;padding:14px;background:var(--surface);border:1px solid var(--divider);border-radius:var(--radius-panel);overflow-wrap:anywhere;min-width:0}
.shot:has(input:checked){border-color:var(--color-accent)}
.shot.gap{border-style:dashed;background:transparent}
.shot p{font-size:14px;line-height:21px;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden}
.meta{display:flex;align-items:center;justify-content:space-between;gap:6px}
.meta strong,.meta button,.shot>div:first-child time{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.meta small{flex:none}
.shot .meta select{width:96px;min-height:30px;margin:0;padding:3px 6px;font-size:12px}
.shot>div:first-child{flex-wrap:nowrap}
.placeholder,.shot .pic{width:100%;aspect-ratio:16/9;min-height:0}
.placeholder{display:grid;place-items:center;background:var(--control);border-radius:var(--radius-control)}
.shot .pic img{height:100%}
.pic{position:relative;overflow:hidden;border-radius:var(--radius-control);background:#090a0c;cursor:zoom-in}
.pic img{aspect-ratio:16/9;object-fit:contain;width:100%}
.pic span{position:absolute;bottom:8px;right:8px;padding:4px 9px;background:#000c;color:white;font-size:12px;border-radius:20px}
@media(prefers-reduced-motion:no-preference){.pic img{transition:transform .2s}.pic:hover img{transform:scale(1.025)}}
dialog.lightbox[open]{display:grid;grid-template-rows:auto minmax(0,1fr) auto auto;gap:12px;width:95vw;max-width:95vw;height:94dvh;max-height:94dvh;margin:auto;padding:16px}
.stage{min-width:0;min-height:0;overflow:auto;background:#090a0c;color:white;border-radius:var(--radius-control)}
.stage img{width:100%;height:100%;object-fit:contain}
.stage img.zoom{width:auto;max-width:none;height:auto;margin:auto}
</style>
