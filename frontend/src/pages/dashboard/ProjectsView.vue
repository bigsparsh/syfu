<template>
  <div class="project-grid" data-item-group>
    <div class="flex flex-wrap gap-2" v-actions>
      <ItemMenu v-for="p in [undefined, ...(selected ? [selected] : [])]"
        :key="p?.id || 'new'" label="Project" :inline="!p">
        <ActionForm
          :label="p ? 'Edit project' : 'New project'"
          :action="() => save(p)"
          @open="start(p)"
          @saved="load"
        >
          <label>Title<input required maxlength="40" v-model.trim="draft.title" /></label>
          <label>Description<textarea maxlength="250" v-model="draft.description" /></label>
          <label
            >Development model<select v-model="draft.sdlcModel">
              <option v-for="(label, id) in MODEL_LABELS" :key="id" :value="id">{{ label }}</option>
            </select></label
          >
          <label><input type="checkbox" v-model="draft.aiTickets" /> AI tickets</label>
        </ActionForm>
        <ActionForm
          v-if="p"
          label="Delete project"
          remove
          :action="() => deleteProjects([selected!.id])"
          @saved="load"
          >Delete {{ p.title }} and its points and saved research? Tasks and agendas will be
          unassigned.</ActionForm
        >
      </ItemMenu>
    </div>
    <div class="collection flex flex-col min-h-0">
      <!-- Toolbar -->
      <div class="h-12 flex items-center gap-3 px-3 border-b border-white/15 shrink-0">
        <Icon name="projects" :size="15" class="text-white" />
        <h2 class="text-[11px] font-bold tracking-[0.22em] text-white uppercase sora">Projects</h2>
        <span class="text-[10px] text-zinc-500 tabular-nums">{{ projects.length }}</span>

        <button
          class="ml-auto w-8 h-8 flex items-center justify-center border border-white/15 text-white disabled:opacity-40"
          title="Refresh"
          :disabled="loading"
          @click="load"
        >
          <Icon name="refresh" :size="14" :class="loading ? 'animate-spin' : ''" />
        </button>
      </div>

      <!-- Loading -->
      <div v-if="loading" class="flex-1 flex flex-col items-center justify-center gap-3 text-zinc-500">
        <Icon name="projects" :size="28" class="animate-pulse" />
        <p class="text-[11px] uppercase tracking-widest">Loading projects…</p>
      </div>

      <!-- Error -->
      <div
        v-else-if="error"
        class="flex-1 flex flex-col items-center justify-center gap-3 px-6 text-center"
      >
        <div class="px-3 py-2 border border-white/15 bg-neutral-900 text-[11px] text-zinc-300 max-w-lg">
          <span class="font-bold text-white uppercase tracking-wider text-[10px] mr-2"
            >API unreachable</span
          >
          {{ error }} — start the backend and refresh.
        </div>
        <button
          class="px-3 h-8 text-[10px] font-bold uppercase tracking-wider bg-accent text-black"
          @click="load"
        >
          Retry
        </button>
      </div>

      <!-- Empty -->
      <div
        v-else-if="!projects.length"
        class="flex-1 flex flex-col items-center justify-center gap-3 px-6 text-center text-zinc-500"
      >
        <Icon name="projects" :size="30" />
        <p class="text-[13px] text-zinc-300">No projects yet.</p>
        <p class="max-w-sm text-[11px] leading-relaxed text-zinc-500">Choose New project to begin.</p>
      </div>

      <!-- Master / detail -->
      <div v-else class="project-detail flex-1 min-h-0">
        <!-- project menu -->
        <aside
          class="w-full shrink-0 flex flex-col border-b lg:border-b-0 lg:border-r border-white/15 min-h-0 max-h-56 lg:max-h-none"
        >
          <div class="flex-1 overflow-y-auto min-h-0">
            <button
              v-for="project in sortedProjects"
              :key="project.id"
              class="w-full text-left px-3 py-2.5 border-b border-white/[0.08] transition-colors"
              :class="project.id === selectedId ? 'bg-accent text-black' : 'text-white hover:bg-white/5'"
              :aria-pressed="project.id === selectedId"
              v-actions="() => selectedId = project.id" @click="selectedId = project.id"
            >
              <span class="flex items-center gap-2">
                <span class="min-w-0 truncate text-[12px] font-semibold">{{ project.title }}</span>
                <span
                  class="ml-auto shrink-0 text-[8px] uppercase tracking-widest"
                  :class="project.id === selectedId ? 'text-black/60' : 'text-zinc-500'"
                >
                  {{ shortModel(project.sdlcModel) }}
                </span>
              </span>
              <span
                class="mt-1 block truncate text-[10px]"
                :class="project.id === selectedId ? 'text-black/60' : 'text-zinc-500'"
              >
                {{ project.description || 'No description' }}
              </span>
            </button>
          </div>
        </aside>

        <!-- selected project -->
        <section v-actions="() => {}" v-if="selected" v-reveal="selectedId" class="flex-1 min-w-0 min-h-0 flex flex-col">
          <div class="px-4 py-3 border-b border-white/15 shrink-0">
            <div class="flex flex-wrap items-center gap-2">
              <h3 class="text-lg font-bold text-white sora">{{ selected.title }}</h3>
              <span
                class="px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-widest bg-accent text-black"
              >
                {{ modelLabel(selected.sdlcModel) }}
              </span>
              <span
                class="px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-widest border"
                :class="
                  selected.aiTickets ? 'border-white/40 text-white' : 'border-white/15 text-zinc-500'
                "
              >
                AI tickets {{ selected.aiTickets ? 'on' : 'off' }}
              </span>
            </div>
            <p class="mt-2 text-[12px] leading-relaxed text-zinc-300">
              {{ selected.description || 'No description yet.' }}
            </p>
          </div>

          <div class="flex-1 overflow-y-auto p-4 space-y-6 min-h-0">
            <ResearchPanel :project="selected.id" />
            <PointsPanel
              :parent="selected.id"
              :points="selected.points"
              :client="projectPoints"
              @changed="load"
            />
            <section>
              <h4 class="text-[10px] font-bold uppercase tracking-[0.18em] text-zinc-500">SDLC flow</h4>
              <div class="mt-2 flex flex-wrap items-center gap-2">
                <template v-for="(stage, index) in stages" :key="stage">
                  <span
                    class="px-2.5 py-1.5 border border-white/20 bg-neutral-900 text-[10px] text-white"
                  >
                    {{ stage }}
                  </span>
                  <span v-if="index < stages.length - 1" class="text-[12px] text-zinc-600">→</span>
                </template>
              </div>
            </section>

            <section class="grid gap-2 sm:grid-cols-2">
              <div class="border border-white/10 p-3">
                <p class="text-[9px] uppercase tracking-widest text-zinc-500">SDLC model</p>
                <p class="mt-1 text-[12px] text-white">{{ modelLabel(selected.sdlcModel) }}</p>
              </div>
              <div class="border border-white/10 p-3">
                <p class="text-[9px] uppercase tracking-widest text-zinc-500">AI tickets</p>
                <p class="mt-1 text-[12px] text-white">
                  {{ selected.aiTickets ? 'Enabled' : 'Disabled' }}
                </p>
              </div>
              <div class="border border-white/10 p-3 sm:col-span-2">
                <p class="text-[9px] uppercase tracking-widest text-zinc-500">Project ID</p>
                <p class="mt-1 text-[11px] text-zinc-300 font-mono break-all">{{ selected.id }}</p>
              </div>
            </section>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { useRoute } from 'vue-router'
import { useWorkspace } from '../../lib/workspace'
import ActionForm from './ActionForm.vue'
import ResearchPanel from './ResearchPanel.vue'
import PointsPanel from './PointsPanel.vue'

import { computed, ref } from 'vue'
import Icon from '../../components/Icon.vue'
import {
  createProjects,
  updateProjects,
  deleteProjects,
  projectPoints,
  listProjects,
  type Project,
  type SdlcModel,
} from '../../lib/projectsApi'

const MODEL_LABELS: Record<SdlcModel, string> = {
  'classic-waterfall': 'Classic waterfall',
  'interactive-waterfall': 'Interactive waterfall',
  spiral: 'Spiral',
}

const MODEL_SHORT: Record<SdlcModel, string> = {
  'classic-waterfall': 'waterfall',
  'interactive-waterfall': 'interactive',
  spiral: 'spiral',
}

const SDLC_STAGES: Record<SdlcModel, string[]> = {
  'classic-waterfall': ['Requirements', 'Design', 'Build', 'Testing', 'Deploy', 'Maintain'],
  'interactive-waterfall': ['Plan', 'Design', 'Build', 'Review', 'Repeat'],
  spiral: ['Objectives', 'Risk analysis', 'Engineering', 'Evaluation'],
}

const draft = ref({ title: '', description: '', sdlcModel: 'spiral' as SdlcModel, aiTickets: true })
function start(p?: Project) {
  draft.value = {
    title: p?.title ?? '',
    description: p?.description ?? '',
    sdlcModel: p?.sdlcModel ?? 'spiral',
    aiTickets: p?.aiTickets ?? true,
  }
}
async function save(p?: Project) {
  if (p) await updateProjects([{ id: p.id, ...draft.value }])
  else selectedId.value = (await createProjects([draft.value]))[0]!.id
}
const projects = ref<Project[]>([])
const selectedId = ref(String(useRoute().query.id ?? ''))
const loading = ref(true)
const error = ref<string | null>(null)

const sortedProjects = computed(() => [...projects.value].sort((a, b) => a.title.localeCompare(b.title)))

const selected = computed(
  () => projects.value.find((project) => project.id === selectedId.value) ?? null,
)

const stages = computed(() => (selected.value ? (SDLC_STAGES[selected.value.sdlcModel] ?? []) : []))

const modelLabel = (model: SdlcModel) => MODEL_LABELS[model] ?? model
const shortModel = (model: SdlcModel) => MODEL_SHORT[model] ?? model

async function load() {
  loading.value = true
  error.value = null
  try {
    projects.value = await listProjects()
    if (!projects.value.some((project) => project.id === selectedId.value)) {
      selectedId.value = sortedProjects.value[0]?.id ?? ''
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
    projects.value = []
  } finally {
    loading.value = false
  }
}

useWorkspace(load)
</script>
