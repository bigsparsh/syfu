<script setup lang="ts">
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import ActionForm from './ActionForm.vue'
import PointsPanel from './PointsPanel.vue'
import { useWorkspace } from '../../lib/workspace'
import { listProjects, type Project } from '../../lib/projectsApi'
import {
  listAgendas,
  createAgendas,
  updateAgendas,
  deleteAgendas,
  agendaPoints,
  type Agenda,
  type AgendaDraft,
  type AgendaTimePeriod,
} from '../../lib/agendaApi'

const agendas = ref<Agenda[]>([])
const periods = ['all', 'weekly', 'monthly', 'yearly'] as const
const period = ref<AgendaTimePeriod | 'all'>('all')
const visible = computed(() => agendas.value.filter(a => period.value === 'all' || a.timePeriod === period.value))
let target = useRoute().query.id
function selectTab(i: number) {
  const next = periods[(i + periods.length) % periods.length]!
  period.value = next
  document.getElementById('period-' + next)?.focus()
}
const projects = ref<Project[]>([])
const error = ref('')
const draft = ref<AgendaDraft>({ title: '', description: '', timePeriod: 'weekly' })
async function load() {
  try {
    const data = await Promise.all([listAgendas(), listProjects()])
    agendas.value = data[0]
    projects.value = data[1]
    if (target) {
      period.value = agendas.value.find(a => a.id === target)?.timePeriod ?? 'all'
      target = null
    }
    error.value = ''
  } catch (e) {
    error.value = String(e)
  }
}
import { nextTick as afterRender } from 'vue'
useWorkspace(async () => {
  await load()
  await afterRender()
  document.querySelector('.found-item, [data-found]')?.scrollIntoView({ block: 'center' })
})
function start(a?: Agenda) {
  draft.value = {
    title: a?.title ?? '',
    description: a?.description ?? '',
    timePeriod: a?.timePeriod ?? (period.value === 'all' ? 'weekly' : period.value),
    project_id: a?.project_id ?? null,
  }
}
async function save(a?: Agenda) {
  if (a) await updateAgendas([{ id: a.id, ...draft.value }])
  else await createAgendas([draft.value])
}
async function saved() {
  period.value = draft.value.timePeriod
  await load()
}
</script>
<template>
  <section class="planner page-grid">
    <div role="tablist" aria-label="Agenda period" v-glide="period" class="glide segmented periods">
      <button v-for="(tab,i) in periods" :key="tab" role="tab" :id="'period-' + tab"
        :aria-selected="period === tab" :tabindex="period === tab ? 0 : -1"
        aria-controls="agenda-list" class="act period-tab" :class="{ primary: period === tab }"
        @click="period = tab" @keydown.left.prevent="selectTab(i - 1)" @keydown.right.prevent="selectTab(i + 1)"
        @keydown.home.prevent="selectTab(0)" @keydown.end.prevent="selectTab(periods.length - 1)">
        {{ tab[0]!.toUpperCase() + tab.slice(1) }}
        <span class="block sm:inline sm:ml-1 tabular-nums" aria-hidden="true">{{ agendas.filter(a => tab === 'all' || a.timePeriod === tab).length }}</span>
      </button>
    </div>
    <div v-reveal="period" role="tabpanel" id="agenda-list" :aria-labelledby="'period-' + period" class="agenda-grid">
    <p v-if="error" role="alert">{{ error }} <button class="act" @click="load">Retry</button></p>
    <article v-actions v-for="a in [undefined, ...visible]" :data-found="(a && a.id === $route.query.id) || undefined" :key="a?.id || 'new'" :class="{ panel: a }">
      <div class="flex flex-wrap items-center gap-2">
        <div class="grow min-w-0 break-words">
          <h2>
            {{ a?.timePeriod || 'Planning goals' }}
            {{ projects.find((p) => p.id === a?.project_id)?.title }}
          </h2>
          <strong>{{ a?.title }}</strong>
        </div>
        <ItemMenu label="Agenda" :inline="!a">
          <ActionForm
            :label="a ? 'Edit agenda' : 'New agenda'"
            @open="start(a)"
            :action="() => save(a)"
            @saved="saved"
          >
            <label>Title<input required maxlength="40" v-model.trim="draft.title" /></label>
            <label
              >Description<textarea required maxlength="250" v-model.trim="draft.description" />
            </label>
            <label
              >Period<select v-model="draft.timePeriod">
                <option>weekly</option>
                <option>monthly</option>
                <option>yearly</option>
              </select></label
            >
            <label
              >Project<select v-model="draft.project_id">
                <option :value="null">Unassigned</option>
                <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.title }}</option>
              </select></label
            >
          </ActionForm>
          <ActionForm
            v-if="a"
            label="Delete agenda"
            remove
            :action="() => deleteAgendas([a!.id])"
            @saved="load"
            >Delete {{ a.title }} and its points?</ActionForm
          >
        </ItemMenu>
      </div>
      <template v-if="a">
        <p class="my-3 break-words">{{ a.description }}</p>
        <PointsPanel :parent="a.id" :points="a.points" :client="agendaPoints" @changed="load" />
      </template>
    </article>
    <p v-if="!visible.length && !error">{{ period === 'all' ? 'Create your first agenda.' : 'No ' + period + ' agendas yet.' }}</p>
    </div>
  </section>
</template>

<style scoped>
@media (max-width: 640px) {
  .period-tab { padding: 5px 1px; font-size: 12px }
}
</style>
