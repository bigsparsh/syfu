<script setup lang="ts">
import ItemMenu from './ItemMenu.vue'
import { vActions } from './itemActions'
import { reactive } from 'vue'
import type { PointsClient, Point } from '../../lib/pointsApi'
import ActionForm from './ActionForm.vue'
const props = defineProps<{ client: PointsClient; parent: string; points: Point[] }>()
const emit = defineEmits(['changed'])
const draft = reactive({ title: '', description: '' })
function start(point?: Point) {
  draft.title = point?.title ?? ''
  draft.description = point?.description ?? ''
}
function save(point?: Point) {
  return point
    ? props.client.update(props.parent, [{ ...draft, id: point.id }])
    : props.client.add(props.parent, [draft])
}
</script>
<template>
  <details class="planner mt-2">
    <summary class="cursor-pointer text-xs text-zinc-300">Points ({{ points.length }})</summary>
    <div v-actions v-for="point in [...points, undefined]" :key="point?.id ?? 'new'" class="line">
      <div v-if="point" class="grow min-w-0 break-words">
        <strong>{{ point.title }}</strong>
        <p>{{ point.description }}</p>
      </div>
      <ItemMenu label="Point" :inline="!point">
        <ActionForm
          :label="point ? 'Edit point' : 'Add point'"
          @open="start(point)"
          :action="() => save(point)"
          @saved="emit('changed')"
        >
          <label>Point title<input required maxlength="40" v-model.trim="draft.title" /></label>
          <label>Description<textarea required maxlength="250" v-model.trim="draft.description" /></label>
        </ActionForm>
        <ActionForm
          v-if="point"
          label="Delete point"
          remove
          :action="() => client.remove(parent, [point!.id])"
          @saved="emit('changed')"
          >Delete {{ point.title }}?</ActionForm
        >
      </ItemMenu>
      </div>
  </details>
</template>
