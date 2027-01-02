<script setup lang="ts">
import ScreenshotDetails from './ScreenshotDetails.vue'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { handle } from '../../lib/pointsApi'
import Icon from '../../components/Icon.vue'

type Frame={label?:string;starred?:boolean;note?:string;confidence?:string;source?:string;reason?:string;role?:string;idle?:number;id:string;app:string;summary:string;missing:boolean}
type Moment={key:string;utc:number;clock:string;manual:boolean;offset:number;frames:Record<string,Frame>}
type Reel={day:string;days:string[];displays:string[];items:Moment[]}
const props=defineProps<{endpoint:string;jump?:{day:string;id:string}}>()
const reel=ref<Reel>(),day=ref(props.jump?.day||''),error=ref(''),loading=ref(false)
const cursor=ref(0),playing=ref(false),speed=ref(1),scale=ref(1)
const scroller=ref<HTMLElement>(),track=ref<HTMLElement>(),dialog=ref<HTMLDialogElement>()
const editor=ref<HTMLElement>(),full=ref(false),scrubbing=ref(false)
const annotation=ref<HTMLDialogElement>(),draft=ref(''),editing=ref<Frame>(),saving=ref(false)
const noteError=ref('')
const expanded=ref(''),zoom=ref(false),dragging=ref(false)
const list=computed(()=>reel.value?.items||[])
const monitors=computed(()=>reel.value?.displays||[])
const active=computed(()=>list.value[cursor.value])
const displayName=(id:string)=>id.replace(/^.*DISPLAY/i,'Display ')
const src=(id:string,thumb=false)=>'/api/desktop/screens/image/'+id+(thumb?'?thumb=true':'')
const hasImage=(m:Moment)=>Object.values(m.frames).some(f=>!f.missing)
function latest(){
  for(let i=list.value.length-1;i>=0;i--)if(hasImage(list.value[i]!))return i
  return -1
}
const count=computed(()=>list.value.filter(hasImage).length)
const pitch=computed(()=>88*scale.value)
const origin=computed(()=>list.value[0]?.utc||0)
const x=(ms:number)=>50+(ms-origin.value)*pitch.value/300000
const width=computed(()=>x(list.value.at(-1)?.utc||0)+50)
const position=computed(()=>x(active.value?.utc||0))
const marks=computed(()=>{
  const result:{x:number;label:string}[]=[]
  if(!list.value.length)return result
  const interval=pitch.value<30?1800000:pitch.value<65?900000:300000
  const last=list.value.at(-1)!.utc
  for(let ms=Math.ceil(origin.value/interval)*interval;ms<=last;ms+=interval){
    const offset=list.value.find(m=>m.utc>=ms)?.offset??0
    result.push({x:x(ms),label:new Date(ms+offset*60000).toISOString().slice(11,16)})
  }
  if(!result.length && list.value[0])result.push({x:50,label:list.value[0].clock})
  return result
})
const clips=computed(()=>list.value.map((m,i)=>{
  const left=x(m.utc)
  const distance=i+1<list.value.length?x(list.value[i+1]!.utc)-left:pitch.value
  return {m,i,left,width:Math.max(3,Math.min(pitch.value,distance)-3)}
}))
const heat=computed(()=>Array.from({length:24},(_,hour)=>{
  const indices:number[]=[]
  let engaged=0,idle=0
  list.value.forEach((m,i)=>{
    if(Number(m.clock.slice(0,2))!==hour||!hasImage(m))return
    indices.push(i)
    const frames=Object.values(m.frames).filter(f=>!f.missing)
    if(frames.some(f=>f.idle===0))engaged++
    else if(frames.every(f=>f.idle===1))idle++
  })
  const label=String(hour).padStart(2,'0')+':00'
  return {hour,label,index:indices[0],n:indices.length,engaged,idle,
    title:label+' · '+indices.length+' moments · '+engaged+' with input · '+idle+' idle'}
}))
const stars=computed(()=>list.value.flatMap((m,i)=>Object.entries(m.frames)
  .filter(([,f])=>f.starred||f.note).map(([d,f])=>({i,id:f.id,title:(f.starred?'★ ':'')+m.clock+' · '+displayName(d)+' · '+(f.note||f.app)}))))
let delta=0,wheelEnd=0
function wheel(e:WheelEvent){
  if(e.ctrlKey||e.shiftKey||!list.value.length)return
  e.preventDefault()
  const move=Math.abs(e.deltaX)>Math.abs(e.deltaY)?e.deltaX:e.deltaY
  if(Math.sign(move)!==Math.sign(delta))delta=0
  delta+=move*(e.deltaMode===1?24:e.deltaMode===2?240:1)
  const steps=Math.trunc(delta/60)
  if(steps){delta-=steps*60;scrubbing.value=true;step(Math.max(-6,Math.min(6,steps)))}
  clearTimeout(wheelEnd)
  wheelEnd=window.setTimeout(()=>{scrubbing.value=false;delta=0},160)
}
function changedFull(){
  full.value=document.fullscreenElement===editor.value
  void nextTick(center)
}
async function fullscreen(){
  try{
    if(full.value)await document.exitFullscreen()
    else await editor.value?.requestFullscreen()
    editor.value?.focus()
  }catch{error.value='Fullscreen unavailable in this window.'}
}
function annotate(frame:Frame){
  playing.value=false
  editing.value=frame
  draft.value=frame.note||''
  noteError.value=''
  annotation.value?.showModal()
}
async function saveMark(frame:Frame,starred:boolean,note:string){
  if(saving.value)return
  saving.value=true
  try{
    await handle(await fetch(props.endpoint+'/mark/'+frame.id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({starred,note})}))
    frame.starred=starred
    frame.note=note.trim()
    annotation.value?.close()
    error.value=''
  }catch(e){if(annotation.value?.open)noteError.value=String(e);else error.value=String(e)}
  finally{saving.value=false}
}
let seq=0,tick=0,refresh=0
function center(){
  const el=scroller.value
  if(el)el.scrollLeft=position.value-el.clientWidth/2
}
function seek(i:number,follow=true){
  if(!list.value.length)return
  cursor.value=Math.min(Math.max(0,i),list.value.length-1)
  if(follow)center()
}
function step(n:number){playing.value=false;seek(cursor.value+n)}
function toggle(){
  if(playing.value){playing.value=false;return}
  if(cursor.value===list.value.length-1)seek(0)
  playing.value=true
}
watch([playing,speed],()=>{
  clearInterval(tick)
  if(playing.value)tick=window.setInterval(()=>{
    if(cursor.value>=list.value.length-1){playing.value=false;return}
    seek(cursor.value+1)
  },1500/speed.value)
})
async function load(background=false){
  const id=++seq
  if(!background){loading.value=true;playing.value=false}
  try{
    const url=props.endpoint+'/filmstrip'+(day.value?'?day='+day.value:'')
    const data=await handle<Reel>(await fetch(url,{cache:'no-store'}))
    if(seq!==id)return
    const old=active.value?.key
    const follow=!old||cursor.value===latest()
    const initial=!reel.value && (!day.value || day.value===props.jump?.day)
    reel.value=data
    day.value=data.day
    const target=initial&&props.jump?data.items.findIndex(m=>Object.values(m.frames).some(f=>f.id===props.jump?.id)):-1
    const previous=data.items.findIndex(m=>m.key===old)
    const index=target>=0?target:previous>=0&&!follow?previous:Math.max(0,latest())
    cursor.value=index
    error.value=''
    await nextTick()
    if(!background||old!==active.value?.key)center()
  }catch(e){if(id===seq)error.value=String(e)}
  finally{if(id===seq)loading.value=false}
}
function choose(value:string){
  if(!value)return
  day.value=value
  reel.value=undefined
  void load()
}
function moveDay(n:number){
  const d=new Date(day.value+'T12:00:00Z')
  d.setUTCDate(d.getUTCDate()+n)
  choose(d.toISOString().slice(0,10))
}
function scrub(e:PointerEvent){
  if(!dragging.value||!track.value)return
  const scroll=scroller.value
  if(scroll&&e.type==='pointermove'){
    const box=scroll.getBoundingClientRect()
    if(e.clientX<box.left+20)scroll.scrollLeft-=20
    if(e.clientX>box.right-20)scroll.scrollLeft+=20
  }
  const left=e.clientX-track.value.getBoundingClientRect().left
  let nearest=0
  for(const c of clips.value){
    if(c.left>left+1)break
    nearest=c.i
  }
  const clip=clips.value[nearest],after=clips.value[nearest+1]
  if(clip&&after&&left>clip.left+clip.width&&after.left-left<left-clip.left)nearest++
  seek(nearest,false)
}
function down(e:PointerEvent){
  if(e.button!==0)return
  playing.value=false
  dragging.value=true
  track.value?.setPointerCapture(e.pointerId)
  scrub(e)
}
function keys(e:KeyboardEvent){
  if(annotation.value?.open||e.target instanceof HTMLInputElement||e.target instanceof HTMLSelectElement)return
  if(!list.value.length)return
  if(e.key==='ArrowLeft')step(-1)
  else if(e.key==='ArrowRight')step(1)
  else if(e.key==='Home')seek(0)
  else if(e.key==='End')seek(list.value.length-1)
  else if(e.key===' '&&!(e.target instanceof HTMLButtonElement))toggle()
  else return
  e.preventDefault()
}
function enlarge(display:string){
  playing.value=false
  expanded.value=display
  zoom.value=false
  void nextTick(()=>dialog.value?.showModal())
}
watch(scale,()=>void nextTick(center))
onMounted(()=>{
  document.addEventListener('fullscreenchange',changedFull)
  void load()
  refresh=window.setInterval(()=>{
    if(!document.hidden&&!playing.value&&!dragging.value&&!loading.value&&!dialog.value?.open&&!annotation.value?.open&&!saving.value&&!scrubbing.value)void load(true)
  },60000)
})
onUnmounted(()=>{document.removeEventListener('fullscreenchange',changedFull);clearTimeout(wheelEnd);seq++;clearInterval(tick);clearInterval(refresh)})
</script>

<template>
  <section ref="editor" tabindex="-1" class="editor panel" @keydown="keys">
    <header class="flex flex-wrap items-center gap-2">
      <button class="act" aria-label="Previous day" :disabled="!day" @click="moveDay(-1)">←</button>
      <input type="date" :value="day" aria-label="Timeline date" @change="choose(($event.target as HTMLInputElement).value)">
      <button class="act" aria-label="Next day" :disabled="!day" @click="moveDay(1)">→</button>
      <select v-if="reel?.days.length" aria-label="Jump to a recording date" value="" @change="choose(($event.target as HTMLSelectElement).value)">
        <option value="" disabled>Recorded days</option>
        <option v-for="d in reel.days" :key="d" :value="d">{{d}}</option>
      </select>
      <small class="grow">{{count}} capture times · {{monitors.length}} displays</small>
      <button class="act" :disabled="loading" @click="load()"><Icon name="refreshCw" :size="15"/> Refresh</button>
    </header>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-if="!active" class="empty">{{loading?'Loading timeline…':'No captures on this day. Choose another recording date.'}}</p>
    <template v-else>
      <div class="previews" @wheel="full&&wheel($event)">
        <article v-for="d in monitors" :key="d">
          <header><strong>{{displayName(d)}}</strong>
            <small class="text-accent" v-if="active.frames[d]?.role">{{active.frames[d]?.role==='active'?'Focused':active.frames[d]?.role==='secondary'?'Secondary':'Focus unknown'}}{{active.frames[d]?.idle?' · Idle':''}}</small><small class="truncate">{{active.frames[d]?.app}}</small></header>
          <button v-if="active.frames[d]?.id&&!active.frames[d]?.missing" class="preview" @click="enlarge(d)" :aria-label="'Enlarge '+displayName(d)+' at '+active.clock">
            <img :key="active.frames[d]!.id" :src="src(active.frames[d]!.id,dragging||scrubbing)" alt="Screenshot preview" draggable="false">
          </button>
          <div v-else class="preview empty">{{active.frames[d]?.missing?'Frame unavailable':'No capture at this time'}}</div>
          <small v-if="active.frames[d]?.confidence" :title="active.frames[d]?.reason">{{active.frames[d]?.confidence}} · {{active.frames[d]?.source}}</small>
          <div v-if="active.frames[d]?.id&&!active.frames[d]?.missing" class="flex items-center gap-2">
            <button class="act" :disabled="saving" :aria-pressed="!!active.frames[d]?.starred" @click="saveMark(active.frames[d]!,!active.frames[d]?.starred,active.frames[d]?.note||'')">{{active.frames[d]?.starred?'★ Saved':'☆ Bookmark'}}</button>
            <button class="act" :disabled="saving" @click="annotate(active.frames[d]!)">{{active.frames[d]?.note?'Edit note':'Add note'}}</button>
            <small class="truncate" :title="active.frames[d]?.note">{{active.frames[d]?.note}}</small>
          </div>
          <p :title="active.frames[d]?.summary">{{active.frames[d]?.summary||'—'}}</p>
        </article>
      </div>
      <div class="controls">
        <time>{{active.clock}}</time>
        <small>{{active.manual?'Manual':'Scheduled'}} · {{cursor+1}} / {{list.length}}</small>
        <div class="transport">
          <button class="act" aria-label="Previous moment" :disabled="!cursor" @click="step(-1)">❮</button>
          <button class="act primary" :disabled="list.length<2" @click="toggle">{{playing?'Pause':'Play'}}</button>
          <button class="act" aria-label="Next moment" :disabled="cursor===list.length-1" @click="step(1)">❯</button>
          <select aria-label="Playback speed" v-model.number="speed"><option v-for="s in [0.5,1,2,4]" :value="s" :key="s">{{s}}×</option></select>
        </div>
        <button class="act" @click="fullscreen">{{full?'Exit fullscreen':'Fullscreen'}}</button>
        <select v-if="stars.length" style="max-width:12rem" aria-label="Bookmarks and notes" value="" @change="playing=false;seek(Number(($event.target as HTMLSelectElement).value));($event.target as HTMLSelectElement).value=''">
          <option value="" disabled>Saved ({{stars.length}})</option>
          <option v-for="item in stars" :key="item.id" :value="item.i">{{item.title}}</option>
        </select>
        <button class="act" :disabled="latest()<0" @click="playing=false;seek(latest())">Latest</button>
        <button class="act" aria-label="Zoom timeline out" :disabled="scale<=0.25" @click="scale/=2">−</button>
        <button class="act" aria-label="Zoom timeline in" :disabled="scale>=4" @click="scale*=2">+</button>
      </div>
      <div>
        <div class="flex justify-between gap-2 flex-wrap"><small>Activity by hour · {{active.clock.slice(0,2)}}:00</small><small>Brighter = more samples with recent input · Gray = idle or unknown</small></div>
        <div class="heat">
          <button v-for="h in heat" :key="h.hour" :disabled="!h.n" :aria-label="h.title" :title="h.title" :class="{here:h.hour===Number(active.clock.slice(0,2))}" @click="playing=false;seek(h.index!)">
            <i :style="{background:h.engaged?'var(--color-accent)':'var(--divider)',opacity:h.engaged?Math.min(1,.24+h.engaged/16):h.n?1:.24}"></i>
            <small>{{h.label.slice(0,2)}}</small>
          </button>
        </div>
      </div>
      <div class="rail" @wheel="wheel">
        <div class="labels">
          <small>Local time</small>
          <strong v-for="d in monitors" :key="d">{{displayName(d)}}</strong>
        </div>
        <div class="scroll" ref="scroller">
          <div class="track" role="slider" tabindex="0" aria-label="Screenshot playhead" :aria-valuemin="1" :aria-valuemax="list.length" :aria-valuenow="cursor+1" :aria-valuetext="active.clock"
            ref="track" :style="{width:width+'px','--pitch':pitch+'px'}" @pointerdown="down" @pointermove="scrub" @lostpointercapture="dragging=false">
            <div class="ticks"><span v-for="mark in marks" :key="mark.x" :style="{left:mark.x+'px'}">{{mark.label}}</span></div>
            <div class="lane" v-for="d in monitors" :key="d">
              <div v-for="c in clips" :key="c.m.key" class="clip" :class="{current:c.i===cursor,missing:!c.m.frames[d]?.id||c.m.frames[d]?.missing}"
                :title="c.m.clock+' · '+(c.m.frames[d]?.label||c.m.frames[d]?.app||'No frame')" :style="{left:c.left+'px',width:c.width+'px'}">
                <span v-if="c.m.frames[d]?.starred||c.m.frames[d]?.note" class="pin">{{c.m.frames[d]?.starred?'★':'●'}}</span>
                <span v-if="c.width>32&&c.m.frames[d]?.label" class="caption">{{c.m.frames[d]?.label}}</span>
                <img loading="lazy" v-if="c.m.frames[d]?.id&&!c.m.frames[d]?.missing" :src="src(c.m.frames[d]!.id,true)" alt="" draggable="false">
              </div>
            </div>
            <div class="needle" :style="{left:position+'px'}"></div>
          </div>
        </div>
      </div>
      <small>Scroll or drag across a track to scrub. Shift + wheel pans. Use ← and → to step through moments. Click a preview to view the screenshot, context and raw OCR.</small>
    </template>
    <dialog ref="annotation" class="panel note" aria-label="Screenshot note">
      <form v-if="editing" class="grid gap-3" @submit.prevent="saveMark(editing,!!editing.starred,draft)">
        <label>Private note · {{active?.clock}}<textarea v-model="draft" maxlength="500" rows="4" autofocus spellcheck="false"></textarea></label>
        <small>{{draft.length}} / 500 · Clear and save to remove this note.</small>
        <p v-if="noteError" role="alert">{{noteError}}</p>
        <div class="flex gap-2"><button class="act primary" :disabled="saving">Save note</button><button class="act" type="button" @click="annotation?.close()">Cancel</button></div>
      </form>
    </dialog>
    <dialog ref="dialog" @close="expanded=''" class="planner large" aria-label="Expanded display">
      <template v-if="expanded&&active">
        <header class="flex items-center flex-wrap gap-2">
          <strong class="grow">{{displayName(expanded)}} · {{active.clock}}</strong>
          <button class="act" @click="zoom=!zoom">{{zoom?'Fit':'100%'}}</button>
          <button class="act" @click="dialog?.close()">Close</button>
        </header>
        <ScreenshotDetails :endpoint="endpoint" :id="active.frames[expanded]?.missing?undefined:active.frames[expanded]?.id">
        <div class="stage">
          <img v-if="active.frames[expanded]?.id&&!active.frames[expanded]?.missing" :class="{zoom}" :src="src(active.frames[expanded]!.id)" alt="Full screenshot">
          <p v-else>No frame at this time</p>
        </div>
        </ScreenshotDetails>
      </template>
    </dialog>
  </section>
</template>

<style scoped>
.editor:fullscreen{overflow:auto;align-content:start;background:var(--surface);padding:16px}
.editor:fullscreen .preview{max-height:54vh}
.heat{display:grid;grid-template-columns:repeat(24,minmax(0,1fr));gap:3px;margin-top:6px}
.heat button{display:grid;gap:3px;justify-items:center;font-size:12px}
.heat i{height:16px;border-radius:4px;width:100%}
.heat .here i,.heat button:enabled:hover i{outline:2px solid currentColor;outline-offset:1px}
@media(max-width:680px){.heat button:not(:nth-child(4n+1)) small{display:none}}
.pin,.caption{position:absolute;z-index:1;background:#090b10db;color:white;font-size:11px;padding:1px 4px;pointer-events:none}
.pin{top:0;left:0;color:#ffd270}.caption{bottom:0;left:0;right:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
dialog.note{margin:auto;width:min(92vw,28rem);background:var(--surface);color:inherit}
dialog.note:not([open]){display:none}
.note textarea{display:block;width:100%;margin-top:8px}
.editor{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;--row:60px}
.editor :is(input[type=date],select){width:auto;max-width:100%;margin:0;min-height:36px}
.previews{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:12px}
.previews article{display:grid;grid-template-columns:minmax(0,1fr);gap:7px;align-content:start}
.previews header,.controls,.transport{display:flex;align-items:center;gap:8px}
.previews header{justify-content:space-between}
.preview{width:100%;aspect-ratio:16/9;max-height:43vh;overflow:hidden;background:#08090b;border-radius:10px;display:grid;place-items:center;cursor:zoom-in}
.preview img,.stage img{width:100%;height:100%;object-fit:contain;min-height:0}
.previews p{font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.empty{padding:30px;text-align:center;color:var(--color-zinc-400);cursor:default}
.controls{flex-wrap:wrap}
.controls time{font:600 20px var(--mono);color:var(--color-accent)}
.transport{margin-inline:auto}
.transport .primary{min-width:72px}
.rail{display:grid;grid-template-columns:auto minmax(0,1fr);background:var(--control);border:1px solid var(--divider);border-radius:12px;overflow:hidden}
.labels{border-right:1px solid var(--divider);font-size:13px}
.labels>*{display:flex;align-items:center;padding-inline:12px;height:var(--row)}
.labels small,.ticks{height:34px}
.scroll{overflow-x:auto;overscroll-behavior-x:contain}
.track{position:relative;min-width:100%;cursor:ew-resize;user-select:none;touch-action:pan-y}
.ticks span{position:absolute;font:12px var(--mono);transform:translateX(-50%);top:6px}
.ticks span:after{content:'';display:block;width:1px;height:8px;background:currentColor;margin:3px auto}
.lane{position:relative;height:var(--row);border-top:1px solid var(--divider)}
.clip{position:absolute;inset-block:4px;overflow:hidden;border-radius:5px;background:#111;opacity:.75}
.clip img{width:100%;height:100%;object-fit:cover}
.clip.current{opacity:1;outline:2px solid var(--color-accent);outline-offset:-2px}
.clip.missing{background:repeating-linear-gradient(135deg,transparent 0 5px,var(--divider) 5px 7px)}
.needle{pointer-events:none;width:2px;background:var(--color-accent);position:absolute;top:24px;bottom:0}
.needle:before{content:'';position:absolute;left:-5px;border-inline:6px solid transparent;border-top:9px solid var(--color-accent)}
dialog.large[open]{display:grid;grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr);gap:10px;width:95vw;max-width:95vw;height:94dvh;max-height:94dvh}
.stage{overflow:auto;background:#090a0c}
.stage img.zoom{width:auto;height:auto;max-width:none;margin:auto}
</style>
