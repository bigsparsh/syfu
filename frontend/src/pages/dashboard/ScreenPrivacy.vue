<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { handle } from '../../lib/pointsApi'
type Pref = { display:string; start:string; end:string; blocked:string[]; days:number }
type State = { settings:Pref; displays:{id:string; width:number; height:number; primary:boolean}[]
  storage:{free:number; used:number; reserve:number; low:boolean; count:number}
  automatic:boolean; next:number|null; enabled:boolean; ready:boolean; viewing:boolean; until:number; status:string }
type Frame = { id:string; utc:number; app:string; state:string }
const base='/api/desktop/screens'
const state=ref<State>()
const prefs=ref<Pref>()
const blocked=ref('')
const until=ref('')
const message=ref('')
const busy=ref(false)
const frames=ref<Frame[]>([])
const offset=ref(0)
const start=ref(''), end=ref(''), full=ref('')
let timer:number
let closed=false
const size=(n:number)=>n<1048576 ? Math.ceil(n/1024)+' KB' : (n/1048576).toFixed(1)+' MB'
async function api<T>(path:string,method='GET',data?:unknown) {
  return handle<T>(await fetch(base+path,{method,cache:'no-store',
    headers:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)}))
}
async function load() {
  if(busy.value) return
  try {
    const next=await api<State>('')
    if(busy.value || closed) return
    state.value=next
    if(!prefs.value) {
      prefs.value={...next.settings,display:next.settings.display || next.displays[0]?.id || ''}
      blocked.value=next.settings.blocked.join(', ')
      if(next.viewing) await page(0)
    }
  } catch(e) { message.value=String(e) }
}
async function page(n:number) {
  frames.value=await api<Frame[]>('/archive?offset='+n)
  offset.value=n
  full.value=''
}
async function run(action:string) {
  if(busy.value || !state.value || !prefs.value) return
  const cfg={...prefs.value,blocked:blocked.value.split(/[,;\n]/).map(x=>x.trim()).filter(Boolean)}
  if(action==='save' && cfg.days && !confirm('Saving this retention rule permanently deletes captures older than '+cfg.days+' days. Continue?')) return
  if(action==='auto' && !confirm('Save an encrypted screenshot every five minutes during the saved hours? This continues in the Windows tray after you close the dashboard. Screenshots can include sensitive data. Use Ctrl+Alt+F10 to pause or quit SYFU from the tray to stop.')) return
  if(action==='start' && !confirm('Enable manual screenshots for this session using the saved monitor and exclusions? Screenshots can contain private information.')) return
  if(action==='capture' && !confirm('Save one screenshot of the selected display in 5 seconds? Switch to the screen you want to capture. Ctrl+Alt+F10 cancels.')) return
  busy.value=true
  message.value=''
  try {
    if(action==='capture') {
      for(let i=5;i>0;i--) {
        message.value='Capturing in '+i+' seconds · Ctrl+Alt+F10 to cancel'
        await new Promise(resolve=>setTimeout(resolve,1000))
        if(closed) return
      }
    }
    const next=action==='save' ? await api<State>('','PUT',cfg)
      : await api<State>('/control/'+action,'POST')
    state.value=next
    if(action==='save') {
      prefs.value={...next.settings}
      blocked.value=next.settings.blocked.join(', ')
      message.value='Preferences saved. Capture is off.'
    }
    if(action==='capture') message.value='Saved one encrypted screenshot.'
    if(action==='view') await page(0)
    if(action==='close') { frames.value=[]; full.value='' }
    window.dispatchEvent(new Event('screen-status'))
  } catch(e) {message.value=String(e)}
  finally {busy.value=false}
}
async function remove(scope:string,key?:string) {
  if(busy.value) return
  busy.value=true
  try {
    const request=scope==='range'?{scope,start:Date.parse(start.value),end:Date.parse(end.value)}:{scope,key}
    const preview=await api<{token:string;count:number}>('/delete-preview','POST',request)
    if(!preview.count) {message.value='No captures in this selection.';return}
    if(!confirm('Permanently delete '+preview.count+' capture(s), including thumbnails and related records?')) return
    await api('/delete?token='+encodeURIComponent(preview.token),'POST')
    await page(0)
    state.value=await api<State>('')
    message.value='Selection deleted.'
  } catch(e) {message.value=String(e)}
  finally {busy.value=false}
}
onMounted(()=>{void load();timer=window.setInterval(load,2000)})
onUnmounted(()=>{closed=true;window.clearInterval(timer)
  if(state.value?.viewing) void api('/control/close','POST').catch(()=>{})
})
</script>
<template>
  <section class="planner grid gap-4 min-w-0">
    <p role="status" v-if="message">{{ message }}</p>
    <template v-if="state && prefs">
      <div class="panel grid gap-3">
        <div class="flex flex-wrap gap-3 items-center">
          <h2 class="grow">Screen privacy</h2><strong class="text-accent">{{ state.status }}</strong>
        </div>
        <p>Each screenshot may include private messages, notifications and passwords.
          Capture starts off after every restart. Images stay local.</p>
        <RouterLink class="text-accent justify-self-start" to="/dashboard/memory?tab=screens">Manage local OCR and screen summaries</RouterLink>
        <p>Automatic sessions run at :00, :05, :10 and every five minutes during saved hours, even after closing the dashboard. Use the SYFU tray icon to reopen or quit. Ctrl+Alt+F10 pauses capture.</p>
        <p v-if="state.automatic" class="text-accent">{{ state.next ? 'Next scheduled check - '+new Date(state.next*1000).toLocaleString() : 'Schedule paused' }}</p>
        <p v-if="!state.ready">Waiting for the Windows tray and Ctrl+Alt+F10 shortcut. If unavailable, check shortcut conflicts.</p>
        <p v-if="state.storage.low" role="alert">Low disk space. Free space before resuming.</p>
        <div class="flex flex-wrap gap-2">
          <template v-if="!state.enabled">
            <button class="act primary" :disabled="busy || !state.ready || !state.settings.display || state.viewing || state.storage.low" @click="run('auto')">Start every 5 minutes</button>
            <button class="act" :disabled="busy || !state.ready || !state.settings.display || state.viewing || state.storage.low" @click="run('start')">Start manual session</button>
          </template>
          <template v-else>
            <button class="act primary" :disabled="busy || state.viewing || state.until>Date.now()/1000 || state.status==='Outside hours'" @click="run('capture')">Capture now</button>
            <button v-if="state.until>Date.now()/1000" class="act" :disabled="busy || state.viewing" @click="run('resume')">Resume</button>
            <button v-else class="act" :disabled="busy" @click="run('pause')">Pause</button>
            <button class="act" :disabled="busy" @click="run('stop')">Stop</button>
          </template>
        </div>
        <div v-if="state.enabled" class="flex flex-wrap items-end gap-2">
          <label>Pause until<input type="datetime-local" v-model="until"></label>
          <button class="act" :disabled="busy || !until" @click="run('pause?until='+Math.floor(Date.parse(until)/1000))">Set pause</button>
        </div>
        <small>Press Ctrl+Alt+F10 anywhere to pause, or use the SYFU tray menu.</small>
      </div>
      <form class="panel grid gap-3" @submit.prevent="run('save')">
        <h2>Capture boundaries</h2>
        <label>Monitor<select v-model="prefs.display" required>
          <option v-for="(m,i) in state.displays" :key="m.id" :value="m.id">Display {{ i+1 }} · {{ m.width }} × {{ m.height }} {{ m.primary?'· Primary':'' }}</option>
        </select></label>
        <div class="flex flex-wrap gap-3">
          <label>From<input type="time" required v-model="prefs.start"></label>
          <label>Until<input type="time" required v-model="prefs.end"></label>
        </div>
        <small>Local time. Equal times allow all day. Overnight ranges are supported.</small>
        <label>Excluded Windows applications<textarea rows="3" v-model="blocked" placeholder="Example.exe, AnotherApp.exe"></textarea></label>
        <small>Skip the whole image if a listed app overlaps this monitor. Use executable names separated by commas. Exclusions cannot detect individual browser tabs or all sensitive content.</small>
        <label>Keep for how many days?<input type="number" required min="0" max="3650" v-model.number="prefs.days"></label>
        <small>0 keeps all images. Saving stops the session. Start again to apply your changes.</small>
        <button class="act justify-self-start" :disabled="busy">Save capture settings</button>
      </form>
      <div class="panel grid gap-3 min-w-0">
        <RouterLink class="text-accent justify-self-start" to="/dashboard/timeline">Browse screenshot timeline</RouterLink>
        <h2>Private archive · {{ state.storage.count }}</h2>
        <p>{{ size(state.storage.used) }} used · {{ size(state.storage.free) }} free · 2 GB reserved</p>
        <p>Encrypted under your Windows account. Excluded from backups, chat and Memory. Opening the archive pauses capture.</p>
        <button class="act justify-self-start" :disabled="busy" @click="run(state.viewing?'close':'view')">{{state.viewing?'Close archive':'Open archive'}}</button>
        <template v-if="state.viewing">
          <img v-if="full" :src="base+'/image/'+full" alt="Selected screenshot" class="w-full">
          <div class="flex flex-wrap items-center gap-3" v-for="frame in frames" :key="frame.id">
            <button v-if="frame.state==='stored'" @click="full=frame.id" aria-label="View screenshot">
              <img class="max-w-32" alt="" :src="base+'/image/'+frame.id+'?thumb=true'">
            </button>
            <span>{{ new Date(frame.utc).toLocaleString() }} · {{ frame.app }} · {{ frame.state }}</span>
            <button class="act" @click="remove('one',frame.id)">Delete</button>
          </div>
          <div class="flex gap-2">
            <button v-if="offset" class="act" @click="page(offset-50)">Newer</button>
            <button v-if="offset+50<state.storage.count" class="act" @click="page(offset+50)">Older</button>
          </div>
          <div class="flex flex-wrap items-end gap-2">
            <label>From<input type="datetime-local" v-model="start"></label>
            <label>Until (exclusive)<input type="datetime-local" v-model="end"></label>
            <button class="act" :disabled="!start || !end || busy" @click="remove('range')">Delete range</button>
            <button class="act" :disabled="!state.storage.count || busy" @click="remove('all')">Delete all</button>
          </div>
        </template>
      </div>
    </template>
  </section>
</template>
