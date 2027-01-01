<script setup lang="ts">
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { ref, watch } from 'vue'
import ActionForm from './ActionForm.vue'
import MarkdownBody from '../../components/MarkdownBody.vue'
import { automation } from '../../lib/automation'
import { createTasks } from '../../lib/tasksApi'
type Note = { id: string; title: string; body: string }
const props = defineProps<{ project: string }>()
const notes = ref<Note[]>([])
const status = ref('')
async function load() {
  const id = props.project
  notes.value = []
  status.value = ''
  try {
    const data = await automation<Note[]>('research/' + id)
    if (props.project === id) notes.value = data
  } catch (e) {
    status.value = String(e)
  }
}
watch(() => props.project, load, { immediate: true })
async function task(n: Note) {
  await createTasks([
    { title: n.title.slice(0, 40), description: n.body.slice(0, 250), project_id: props.project },
  ])
  status.value = 'Created task for ' + n.title
}
</script>
<template>
  <section class="planner">
    <h2>Project research</h2>
    <p role="status">{{ status }}</p>
    <p v-if="!notes.length">Save an assistant reply from Chat to collect research here.</p>
    <details v-actions v-for="n in notes" :key="n.id" class="py-2">
      <summary class="cursor-pointer">{{ n.title }}</summary>
      <MarkdownBody :content="n.body" />
      <div class="flex gap-2 mt-3">
        <ItemMenu label="Research">
          <ActionForm label="Create task" :action="() => task(n)"
            >Create a project task from the first 40 title characters and 250 characters of the
            note?</ActionForm
          >
          <ActionForm
            label="Delete research"
            remove
            :action="() => automation('research/' + n.id, 'DELETE')"
            @saved="load"
            >Delete {{ n.title }}?</ActionForm
          >
        </ItemMenu>
      </div>
    </details>
  </section>
</template>
