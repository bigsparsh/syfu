<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { handle } from '../../lib/pointsApi'
type Pref = { idle_minutes:number; displays:string[]; always:boolean; start:string; end:string; blocked:string[]; days:number }
type Startup = {capture:boolean;ocr:boolean}
type State = { startup:Startup; startup_warning:string; processing:boolean; saved?:number; skipped?:Record<string,string>; settings:Pref; displays:{id:string; width:number; height:number; primary:boolean}[]
  storage:{gib:number; budget:number; unique:number; saved:number; growth:number; days:number|null; capped:boolean; free:number; used:number; reserve:number; low:boolean; count:number}
  automatic:boolean; next:number|null; enabled:boolean; ready:boolean; viewing:boolean; until:number; status:string }
type Frame = { display:string; id:string; utc:number; app:string; state:string }
const base='/api/desktop/screens'
const state=ref<State>()
const prefs=ref<Pref>()
const nameOf=(id:string)=>id.replace(/^.*DISPLAY/i,'Display ')
const offline=computed(()=>(prefs.value?.displays??[]).filter(id=>!state.value?.displays.some(m=>m.id===id)))
const changed=computed(()=>{
  const a=prefs.value,b=state.value?.settings
  return !a || !b || a.always!==b.always || a.start!==b.start || a.end!==b.end ||
    a.displays.length!==b.displays.length || a.displays.some(id=>!b.displays.includes(id))
})
const blocked=ref('')
const until=ref('')
const message=ref('')
const busy=ref(false)
const frames=ref<Frame[]>([])
const offset=ref(0)
const start=ref(''), end=ref(''), full=ref('')
let timer:number
let closed=false
const budget=ref(0)
async function saveBudget(){
  if(busy.value || typeof budget.value!=='number') return
  busy.value=true
  try {
    state.value=await api<State>('/budget','PUT',{gib:budget.value})
    message.value='Storage limit saved.'
  } catch(e){message.value=String(e)}
  finally {busy.value=false}
}
const size=(n:number)=>n>=1073741824 ? (n/1073741824).toFixed(2)+' GiB' : n<1048576 ? Math.ceil(n/1024)+' KB' : (n/1048576).toFixed(1)+' MB'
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
      budget.value=next.storage.gib
      prefs.value={...next.settings,displays:next.settings.displays.length?[...next.settings.displays]:next.displays.slice(0,1).map(m=>m.id)}
      blocked.value=next.settings.blocked.join(', ')
      if(next.viewing) await page(0)
    }
  } catch(e) { message.value=String(e) }
}
async function startup(capture:boolean,ocr:boolean) {
  if(!state.value || busy.value) return
  busy.value=true
  try {
    state.value=await api<State>('/startup','PUT',{capture,ocr})
    message.value='Startup choices saved. They take effect the next time SYFU starts.'
  } catch(e) { message.value=String(e) }
  finally { busy.value=false }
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
  const saved=state.value.settings
  const monitors=saved.displays.map(nameOf).join(', ')
  const hours=saved.always?'at any hour':'from '+saved.start+' to '+saved.end
  if(action==='auto' && !confirm('Save a separate screenshot every five minutes on '+monitors+' '+hours+'? This continues in the Windows tray after you close the dashboard. Screenshots can include sensitive data. Use Ctrl+Alt+F10 to pause or quit SYFU from the tray to stop.')) return
  if(action==='start' && !confirm('Enable manual screenshots for this session on '+monitors+' '+hours+' with the saved exclusions? Screenshots can contain private information.')) return
  if(action==='capture' && !confirm('Capture '+monitors+' in 5 seconds? Switch to the screen you want to capture. Ctrl+Alt+F10 cancels.')) return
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
    if(action==='capture') message.value=['Screenshots saved: '+next.saved,...Object.entries(next.skipped??{}).map(([id,why])=>nameOf(id)+' - '+why)].join(' · ')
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
      <form class="panel grid gap-3" @submit.prevent="saveBudget">
        <h2>Screenshot storage</h2>
        <div class="grid gap-3 grid-cols-[repeat(auto-fit,minmax(min(100%,10rem),1fr))]">
          <div>Images &amp; previews<br><strong>{{size(state.storage.used)}}</strong></div>
          <div>Shared copies saved<br><strong>{{size(state.storage.saved)}}</strong></div>
          <div>Next 30 days<br><strong>{{size(state.storage.growth)}}</strong></div>
          <div>Estimated time left<br><strong>{{state.storage.low?'Paused':state.storage.days===null?'Collecting data':state.storage.days===0?'Under a day':state.storage.days+' days'}}</strong></div>
        </div>
        <progress v-if="state.storage.budget" class="w-full" :max="state.storage.budget" :value="state.storage.used" aria-label="Image storage used"/>
        <p>{{state.storage.count}} captures &middot; {{state.storage.unique}} image files &middot; {{size(state.storage.free)}} free on disk. Estimates use retained images from up to seven days.</p>
        <div class="flex flex-wrap items-end gap-3">
          <label>Image limit (GiB)<input required type="number" min="0" max="1048576" step="0.01" v-model.number="budget"></label>
          <button class="act primary" :disabled="busy || budget===state.storage.gib">Save limit</button>
        </div>
        <p>Use 0 for no limit. Capture pauses before exceeding the limit. No images are deleted by this setting. The disk reserve still applies.</p>
      </form>
      <section class="panel grid gap-3">
        <h2>When SYFU starts</h2>
        <p>Includes Windows sign-in. Capture saves a separate screenshot every five minutes on
          {{state.settings.displays.map(nameOf).join(' and ') || 'your saved monitors'}}
          {{state.settings.always?'at any hour':'from '+state.settings.start+' to '+state.settings.end}}.
          Local OCR processes queued and new screenshots. Qwen generates daily plaintext summaries outside your vault.</p>
        <div class="monitor-grid">
          <label class="monitor"><input type="checkbox" role="switch" :checked="state.startup.capture"
            :disabled="busy || (!state.startup.capture && (!state.settings.displays.length || changed))"
            @change="startup(!state.startup.capture,state.startup.ocr)">Start capture</label>
          <label class="monitor"><input type="checkbox" role="switch" :checked="state.startup.ocr"
            :disabled="busy" @change="startup(state.startup.capture,!state.startup.ocr)">Start local OCR</label>
        </div>
        <button v-if="!state.startup.capture || !state.startup.ocr" class="act primary justify-self-start"
          :disabled="busy || changed || !state.settings.displays.length" @click="startup(true,true)">Enable both at startup</button>
        <button v-else class="act justify-self-start" :disabled="busy" @click="startup(false,false)">Disable both at startup</button>
        <small>Startup choices save immediately. Pause and Stop apply to the current session. Lock, exclusions and disk safeguards stay active.</small>
        <p role="alert" v-if="state.startup_warning">{{state.startup_warning}}</p>
      </section>
      <div class="panel grid gap-3">
        <div class="flex flex-wrap gap-3 items-center">
          <h2 class="grow">Screen privacy</h2><strong class="text-accent">{{ state.status }}</strong>
        </div>
        <p>Each screenshot may include private messages, notifications and passwords.
          Images stay local.</p>
        <RouterLink class="text-accent justify-self-start" to="/dashboard/memory?tab=screens">Local OCR {{state.processing?'on':'off'}} · Manage screen summaries</RouterLink>
        <p>Automatic sessions run at :00, :05, :10 and every five minutes when allowed by your schedule, even after closing the dashboard. Use the SYFU tray icon to reopen or quit. Ctrl+Alt+F10 pauses capture.</p>
        <p v-if="state.automatic" class="text-accent">{{ state.next ? 'Next scheduled check - '+new Date(state.next*1000).toLocaleString() : 'Schedule paused' }}</p>
        <p v-if="changed">Save your monitor and schedule changes before starting a new session.</p>
        <p v-if="!state.ready">Waiting for the Windows tray and Ctrl+Alt+F10 shortcut. If unavailable, check shortcut conflicts.</p>
        <p v-if="state.storage.low" role="alert">{{state.storage.capped?'Image limit reached. Increase the limit or free archive space before resuming.':'Low disk space. Free space before resuming.'}}</p>
        <div class="flex flex-wrap gap-2">
          <template v-if="!state.enabled">
            <button class="act primary" :disabled="busy || !state.ready || changed || !state.settings.displays.length || state.storage.low" @click="run('auto')">Start every 5 minutes</button>
            <button class="act" :disabled="busy || !state.ready || changed || !state.settings.displays.length || state.storage.low" @click="run('start')">Start manual session</button>
          </template>
          <template v-else>
            <button class="act primary" :disabled="busy || state.until>Date.now()/1000 || state.status==='Outside hours'" @click="run('capture')">Capture now</button>
            <button v-if="state.until>Date.now()/1000" class="act" :disabled="busy" @click="run('resume')">Resume</button>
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
        <fieldset class="grid gap-2 min-w-0">
          <legend class="mb-2">Monitors · {{prefs.displays.length}} selected</legend>
          <div class="monitor-grid">
            <label v-for="m in state.displays" :key="m.id" class="monitor">
              <input type="checkbox" v-model="prefs.displays" :value="m.id">
              <span>{{nameOf(m.id)}} {{m.primary?'· Primary':''}}<small class="block">{{m.width}} × {{m.height}}</small></span>
            </label>
            <label v-for="id in offline" :key="id" class="monitor">
              <input type="checkbox" v-model="prefs.displays" :value="id">{{nameOf(id)}} · Disconnected
            </label>
          </div>
          <small v-if="offline.length">Disconnected screens are skipped. Reconnect or deselect them before saving.</small>
          <small v-else>Each selected monitor saves a separate image. Exclusions apply per monitor.</small>
        </fieldset>
        <div class="flex flex-wrap items-end gap-3">
          <label>From<input type="time" required v-model="prefs.start" :disabled="prefs.always"></label>
          <label>Until<input type="time" required v-model="prefs.end" :disabled="prefs.always"></label>
          <label class="monitor"><input type="checkbox" role="switch" v-model="prefs.always">Capture always</label>
        </div>
        <small v-if="prefs.always">All hours during a started session. Pause, lock and app exclusions still apply.</small>
        <small v-else-if="prefs.start===prefs.end">Choose different times or enable Capture always.</small>
        <small v-else>Local time. Overnight ranges are supported.</small>
        <label>Excluded Windows applications<textarea rows="3" v-model="blocked" placeholder="Example.exe, AnotherApp.exe"></textarea></label>
        <small>Skip the whole image if a listed app overlaps this monitor. Use executable names separated by commas. Exclusions cannot detect individual browser tabs or all sensitive content.</small>
        <label>Idle after (minutes)<input type="number" min="1" max="120" required v-model.number="prefs.idle_minutes"></label>
        <small>Uses time since Windows last received input. No keystrokes are recorded. Captures continue while idle and remain unscored unless reviewed.</small>
        <label>Keep for how many days?<input type="number" required min="0" max="3650" v-model.number="prefs.days"></label>
        <small>0 keeps all images. Saving stops the session. Start again to apply your changes.</small>
        <button class="act justify-self-start" :disabled="busy || !prefs.displays.length || !!offline.length || (!prefs.always && prefs.start===prefs.end)">Save capture settings</button>
      </form>
      <div class="panel grid gap-3 min-w-0">
        <RouterLink class="text-accent justify-self-start" to="/dashboard/timeline">Browse screenshot timeline</RouterLink>
        <h2>Private archive · {{ state.storage.count }}</h2>
        <p>{{ size(state.storage.used) }} used · {{ size(state.storage.free) }} free · 2 GB reserved</p>
        <p>Encrypted under your Windows account. Excluded from backups, chat and Memory.</p>
        <button class="act justify-self-start" :disabled="busy" @click="run(state.viewing?'close':'view')">{{state.viewing?'Close archive':'Open archive'}}</button>
        <template v-if="state.viewing">
          <img v-if="full" :src="base+'/image/'+full" alt="Selected screenshot" class="w-full">
          <div class="flex flex-wrap items-center gap-3" v-for="frame in frames" :key="frame.id">
            <button v-if="frame.state==='stored'" @click="full=frame.id" aria-label="View screenshot">
              <img class="max-w-32" alt="" :src="base+'/image/'+frame.id+'?thumb=true'">
            </button>
            <span>{{ new Date(frame.utc).toLocaleString() }} · {{ nameOf(frame.display) }} · {{ frame.app }} · {{ frame.state }}</span>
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

<style scoped>
.monitor-grid{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),255px))}
label.monitor{display:flex;align-items:center;gap:10px;cursor:pointer;padding:10px 14px;border-radius:var(--radius-control);border:1px solid var(--divider)}
label.monitor:has(:checked){border-color:var(--color-accent);background:color-mix(in srgb,var(--color-accent) 8%,transparent)}
input[type=time]:disabled{opacity:.45}
</style>
