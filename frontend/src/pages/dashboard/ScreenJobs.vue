<script setup lang="ts">
import ScreenContext from './ScreenContext.vue'
import { ref, onMounted, onUnmounted } from 'vue'
import { handle } from '../../lib/pointsApi'
type Info = {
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
