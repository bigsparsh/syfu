<script setup lang="ts">
import { computed, ref, watch, onUnmounted, nextTick } from 'vue'
import { handle } from '../../lib/pointsApi'
type Detail={summary:string|null;source:string;confidence:string;reason:string;processing:string;body:string|null;enabled:boolean;active:boolean;failed:number|null}
const props=defineProps<{endpoint:string;id?:string;terms?:string[]}>()
const detail=ref<Detail>(),error=ref(''),find=ref(''),pane=ref<HTMLElement>(),selected=ref(0)
const open=ref(true)
let version=0,timer=0
async function read(){
  const key=props.id
  if(!key||!open.value)return
  const id=++version
  clearTimeout(timer)
  try{
    const value=await handle<Detail>(await fetch(props.endpoint+'/details/'+key,{cache:'no-store'}))
    if(id!==version)return
    detail.value=value
    error.value=''
    if(value.active&&(value.failed===0||['running','waiting','deferred'].includes(value.processing))){
      timer=window.setTimeout(read,5000)
    }
  }catch(e){if(id===version){error.value=String(e);detail.value=undefined}}
}
watch([()=>props.id,open],()=>{
  version++
  clearTimeout(timer)
  detail.value=undefined
  error.value=''
  find.value=''
  if(props.id&&open.value)void read()
},{immediate:true})
onUnmounted(()=>{version++;clearTimeout(timer)})
const chunks=computed(()=>{
  const text=detail.value?.body||''
  const terms=find.value.trim()?[find.value.trim()]:props.terms||[]
  if(!terms.length)return [text]
  const pattern=terms.filter(Boolean).map(t=>t.replace(/[.*+?^$()|[\]\\]/g,'\\$&')).join('|')
  return pattern?text.split(new RegExp('('+pattern+')','ig')):[text]
})
const count=computed(()=>Math.floor(chunks.value.length/2))
function jump(n:number){
  if(!count.value)return
  selected.value=(n+count.value)%count.value
  void nextTick(()=>pane.value?.querySelectorAll('mark')[selected.value]?.scrollIntoView({block:'nearest'}))
}
watch(chunks,()=>{selected.value=0;if(pane.value)pane.value.scrollTop=0;jump(0)})
</script>
<template>
  <div class="inspect" :class="{split:open&&id}">
    <div class="image-pane"><slot/>
      <button v-if="id" class="act toggle" :aria-expanded="open" @click="open=!open">{{open?'Hide text':'Context & OCR'}}</button>
    </div>
    <aside v-if="open&&id" @keydown.stop>
      <div class="flex items-center justify-between"><strong>Context</strong><button class="act" @click="read">Refresh</button></div>
      <p v-if="error" role="alert">{{error}}</p>
      <small v-else-if="!detail">Loading local text…</small>
      <template v-else>
        <p>{{detail.summary||'Context '+(detail.processing||'unavailable')}}</p>
        <small v-if="detail.confidence">{{detail.confidence}} · {{detail.source}} · {{detail.reason}}</small>
        <strong class="raw">Raw OCR</strong>
        <small v-if="!detail.enabled">Enable encrypted OCR under Search screenshots to store text.</small>
        <template v-else>
          <small v-if="detail.failed===1">OCR failed. Retry with Index missing screenshots.</small>
          <small v-else-if="detail.failed===0">{{detail.active?'Queued for local OCR.':'Queued. Start local processing in Screen context.'}}</small>
          <small v-else-if="!detail.body?.trim()">No readable text detected.</small>
          <template v-if="detail.body?.trim()">
            <div class="find">
              <input type="search" v-model="find" maxlength="180" spellcheck="false" autocomplete="off" aria-label="Find in OCR" placeholder="Find in OCR" @keydown.enter.prevent="jump(selected+1)">
              <small>{{count?selected+1:0}}/{{count}}</small>
              <button class="act" :disabled="!count" aria-label="Previous match" @click="jump(selected-1)">↑</button>
              <button class="act" :disabled="!count" aria-label="Next match" @click="jump(selected+1)">↓</button>
            </div>
            <div class="text" ref="pane" tabindex="0"><template v-for="(chunk,i) in chunks" :key="i"><mark v-if="i%2" :class="{current:i===selected*2+1}">{{chunk}}</mark><template v-else>{{chunk}}</template></template></div>
          </template>
        </template>
      </template>
    </aside>
  </div>
</template>
<style scoped>
.inspect{display:grid;min-width:0;min-height:0;grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr);gap:12px}
.split{grid-template-columns:minmax(0,1fr) clamp(310px,30vw,540px)}
.image-pane{position:relative;display:grid;grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr)}
.toggle{position:absolute;top:8px;right:8px;opacity:.9}
aside{display:flex;flex-direction:column;gap:10px;overflow:auto;background:var(--control);padding:14px;border-radius:12px;overflow-wrap:anywhere}
.raw{border-top:1px solid var(--divider);padding-top:12px}
.find{display:grid;grid-template-columns:minmax(0,1fr) auto auto auto;align-items:center;gap:6px}
.find input{min-width:0;width:100%;margin:0}
.text{flex:1;min-height:110px;overflow:auto;white-space:pre-wrap;font:13px/1.65 var(--mono,monospace);user-select:text;overflow-wrap:anywhere}
mark{background:#f8da78;color:#1c1820}
mark.current{background:var(--color-accent);color:var(--surface)}
@media(max-width:800px){.split{grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr) minmax(0,1fr)}}
</style>
