<script setup lang="ts">
import { computed } from 'vue'
import type { ToolEvent } from '../../lib/chatApi'

type Question = { question: string; options: string[]; kind: 'single' | 'multiple' | 'text' }
const props = defineProps<{ call: ToolEvent; disabled: boolean }>()
const emit = defineEmits<{ answer: [answer: string] }>()
const questions = computed<Question[]>(() => {
  try {
    return JSON.parse(props.call.result || '{}').questions ?? []
  } catch { return [] }
})
const state = computed(() => props.call.questionState!)
const current = computed(() => questions.value[state.value.index])
const answer = computed(() => state.value.answers[state.value.index]!)
const filled = computed(() => Boolean(answer.value.choices.length || answer.value.text.trim()))
function select(option: string) {
  const a = answer.value
  if (current.value?.kind === 'single') {
    a.text = ''
    a.choices = [option]
  } else {
    a.choices = a.choices.includes(option) ? a.choices.filter(x => x !== option) : [...a.choices, option]
  }
}
function advance(skip = false) {
  if (props.disabled || (!skip && !filled.value)) return
  if (skip) state.value.answers[state.value.index] = { text: '', choices: [] }
  if (state.value.index < questions.value.length - 1) {
    state.value.index++
    return
  }
  emit('answer', questions.value.map((q, i) => {
    const a = state.value.answers[i]!
    const response = [...a.choices, a.text.trim()].filter(Boolean).join(', ')
    return q.question + '\n' + (response || '(Skipped)')
  }).join('\n\n'))
}
</script>

<template>
  <form v-if="state && current" class="planner questions" @submit.prevent="advance()">
    <div class="flex justify-between gap-4 text-xs text-zinc-400">
      <span>Question {{ state.index + 1 }} of {{ questions.length }}</span>
      <span>{{ current.kind === 'multiple' ? 'Choose any' : current.kind === 'single' ? 'Choose one' : 'Write an answer' }}</span>
    </div>
    <progress :value="state.index + 1" :max="questions.length" aria-label="Question progress" />
    <fieldset :key="state.index" class="grid gap-2 min-w-0" :disabled="disabled" data-enter>
      <legend class="font-semibold text-base mb-3">{{ current.question }}</legend>
      <label v-for="option in current.options" :key="option" class="choice"
        :class="{ picked: answer.choices.includes(option) }">
        <input :type="current.kind === 'single' ? 'radio' : 'checkbox'" name="choice"
          :checked="answer.choices.includes(option)" @change="select(option)" />
        <span>{{ option }}</span>
      </label>
      <textarea v-model="answer.text" rows="2" maxlength="1000" aria-label="Your answer"
        :placeholder="current.kind === 'text' ? 'Your answer' : 'Or write your own answer'"
        @input="current.kind === 'single' && (answer.choices = [])" />
    </fieldset>
    <div class="flex items-center gap-2 flex-wrap">
      <button v-if="state.index" type="button" class="act" :disabled="disabled" @click="state.index--">Back</button>
      <button type="button" class="ml-auto act" :disabled="disabled" @click="advance(true)">Skip</button>
      <button class="act primary" :disabled="disabled || !filled" type="submit">
        {{ state.index + 1 === questions.length ? 'Send answers' : 'Next' }}
      </button>
    </div>
  </form>
</template>

<style scoped>
.questions { display: grid; gap: 12px; width: min(420px, 100%); padding: 8px 0; overflow-wrap: anywhere }
.questions progress { width: 100%; height: 4px }
.questions .choice { display: flex; flex-direction: row; align-items: center; gap: 10px; padding: 10px 12px;
  border: 1px solid var(--stroke); border-radius: 10px; cursor: pointer; transition: background .15s }
.choice:hover, .choice.picked { background: var(--control) }
.questions .choice.picked { border-color: var(--color-accent) }
.questions textarea { width: 100%; max-width: 100%; resize: vertical }
</style>
