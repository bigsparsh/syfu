<script setup lang="ts">
import { ref } from 'vue'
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
} from '../../lib/agendaApi'

const agendas = ref<Agenda[]>([])
const projects = ref<Project[]>([])
const error = ref('')
const draft = ref<AgendaDraft>({ title: '', description: '', timePeriod: 'weekly' })
async function load() {
  try {
    const data = await Promise.all([listAgendas(), listProjects()])
    agendas.value = data[0]
    projects.value = data[1]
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
    timePeriod: a?.timePeriod ?? 'weekly',
    project_id: a?.project_id ?? null,
  }
}
function save(a?: Agenda) {
  return a ? updateAgendas([{ id: a.id, ...draft.value }]) : createAgendas([draft.value])
}
</script>
<template>
  <section class="planner grid gap-3">
    <p v-if="error" role="alert">{{ error }} <button class="act" @click="load">Retry</button></p>
    <article v-for="a in [undefined, ...agendas]" :data-found="(a && a.id === $route.query.id) || undefined" :key="a?.id || 'new'" :class="{ panel: a }">
      <div class="flex flex-wrap items-center gap-2">
        <div class="grow min-w-0 break-words">
          <h2>
            {{ a?.timePeriod || 'Planning goals' }}
            {{ projects.find((p) => p.id === a?.project_id)?.title }}
          </h2>
          <strong>{{ a?.title }}</strong>
        </div>
        <ActionForm
          :label="a ? 'Edit agenda' : 'New agenda'"
          @open="start(a)"
          :action="() => save(a)"
          @saved="load"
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
      </div>
      <template v-if="a">
        <p class="my-3 break-words">{{ a.description }}</p>
        <PointsPanel :parent="a.id" :points="a.points" :client="agendaPoints" @changed="load" />
      </template>
    </article>
    <p v-if="!agendas.length && !error">Create a weekly, monthly or yearly goal to get started.</p>
  </section>
</template>
