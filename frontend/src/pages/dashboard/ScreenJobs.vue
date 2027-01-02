<script setup lang="ts">
import ScreenContext from './ScreenContext.vue'
import { ref, onMounted, onUnmounted } from 'vue'
import { handle } from '../../lib/pointsApi'
type Monitor={display:string;selected:boolean;connected:boolean;focused:boolean;failures:number;utc?:number;processed?:number;capture_ms?:number;processing_ms?:number;idle?:number;role?:string}
type Info = {
  monitors:Monitor[];alerts:string[];idle:number|null;threshold:number;recovered:number
  status:string; enabled:boolean; automatic:boolean; next:number|null; last:number|null
  counts:Record<string,number>; gaps:{slot:number;display:string;result:string}[]
}
const info=ref<Info>()
const error=ref('')
let timer:number
async function refresh() {
  try {
    info.value=await handle<Info>(await fetch('/api/desktop/screens/jobs',{cache:'no-store'}))
    error.value=''
  } catch(e) { error.value=String(e) }
}
async function pause() {
  try {
    await handle(await fetch('/api/desktop/screens/control/pause',{method:'POST'}))
    await refresh()
    window.dispatchEvent(new Event('screen-status'))
  } catch(e) { error.value=String(e) }
}
onMounted(()=>{ void refresh(); timer=window.setInterval(refresh,5000) })
onUnmounted(()=>window.clearInterval(timer))
const date=(ms:number)=>new Date(ms).toLocaleString()
</script>
<template>
  <div class="grid gap-4 md:grid-cols-2">
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="info">
      <section class="panel grid gap-3 md:col-span-2">
        <div class="flex flex-wrap items-center gap-3">
          <h2 class="grow">Monitor activity</h2>
          <strong class="text-accent">{{info.idle===null?'Input unavailable':info.idle>=info.threshold*60?'Idle':'Recent input'}}</strong>
          <small v-if="info.idle!==null">{{Math.floor(info.idle/60)}}m {{info.idle%60}}s since input · {{info.threshold}}m threshold</small>
        </div>
        <p role="alert" v-for="alert in info.alerts" :key="alert">{{alert}}</p>
        <div class="monitors">
          <article v-for="m in info.monitors" :key="m.display" class="grid gap-2">
            <div class="flex items-center gap-2 flex-wrap">
              <strong class="grow">{{m.display.replace(/^.*DISPLAY/i,'Display ')}}</strong>
              <span class="text-accent">{{!m.connected?'Disconnected':m.focused?'Focused':'Connected'}}</span>
            </div>
            <small>{{m.selected?'Selected':'Not selected'}} {{m.role?' · Last frame '+m.role:''}} {{m.idle?' · Idle':''}}</small>
            <p>Last saved · {{m.utc?date(m.utc):'No captures'}} {{m.capture_ms!=null?' · '+m.capture_ms+' ms':''}}</p>
            <p>Last processed · {{m.processed?date(m.processed):'No timing yet'}} {{m.processing_ms!=null?' · '+(m.processing_ms/1000).toFixed(1)+' s':''}}</p>
            <small v-if="m.failures">{{m.failures}} consecutive capture failures</small>
          </article>
        </div>
        <small>Focus follows the foreground window. Only saved displays are captured. Reconnected displays resume at the next scheduled interval.</small>
        <small v-if="info.recovered">{{info.recovered}} interrupted processing jobs recovered at startup.</small>
      </section>
      <section class="panel grid content-start gap-3">
        <div class="flex items-center flex-wrap gap-2">
          <h2 class="grow">Screen capture</h2><strong class="text-accent">{{ info.status }}</strong>
        </div>
        <p>Next check &middot; {{ info.next ? date(info.next*1000) : info.automatic ? 'Paused' : 'No schedule' }}</p>
        <p>Last saved &middot; {{ info.last ? date(info.last) : 'No images yet' }}</p>
        <details v-if="info.gaps.length">
          <summary class="cursor-pointer">Recent skipped or failed captures</summary>
          <p v-for="gap in info.gaps" :key="gap.display+gap.slot">{{ date(gap.slot*1000) }} &middot; {{ gap.display }} · {{ gap.result }}</p>
        </details>
        <div class="flex items-center flex-wrap gap-2">
          <RouterLink class="act" to="/dashboard/settings?section=screens">Screen privacy</RouterLink>
          <button v-if="info.enabled" class="act" @click="pause">Pause capture</button>
        </div>
      </section>
      <ScreenContext compact />
    </template>
  </div>
</template>

<style scoped>
.monitors{display:grid;gap:var(--gap);grid-template-columns:repeat(auto-fit,minmax(min(100%,310px),1fr))}
.monitors article{padding:16px;border-radius:12px;background:var(--control);border:1px solid var(--divider);font-variant-numeric:tabular-nums}
</style>
