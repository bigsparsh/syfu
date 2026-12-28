<script setup lang="ts">
import { ref } from 'vue'
const props = defineProps<{
  label: string
  heading?: string
  remove?: boolean
  action: () => Promise<unknown>
}>()
const emit = defineEmits(['open', 'saved'])
const modal = ref<HTMLDialogElement>()
const busy = ref(false)
const error = ref('')
function open() {
  error.value = ''
  emit('open')
  modal.value?.showModal()
}
async function submit() {
  if (busy.value) return
  busy.value = true
  try {
    await props.action()
    modal.value?.close()
    emit('saved')
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <button type="button" class="act" :class="{ danger: remove }" @click="open">{{ label }}</button>
  <Teleport to="body">
    <dialog
      ref="modal"
      class="planner"
      :aria-label="heading || label"
      @cancel="busy && $event.preventDefault()"
    >
      <form @submit.prevent="submit">
        <h2>{{ heading || label }}</h2>
        <fieldset :disabled="busy" class="grid gap-4 min-w-0">
          <slot />
          <p role="alert" v-if="error" class="text-red-300">{{ error }}</p>
          <div class="flex justify-end gap-2">
            <button type="button" class="act" @click="modal?.close()">Cancel</button>
            <button class="act primary" type="submit">
              {{ busy ? 'Saving…' : remove ? 'Confirm delete' : 'Save' }}
            </button>
          </div>
        </fieldset>
      </form>
    </dialog>
  </Teleport>
</template>
