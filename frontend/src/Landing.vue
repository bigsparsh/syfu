<script setup lang="ts">
import Icon from './components/Icon.vue'
const features = [
  { page: 'tasks', title: 'Tasks', icon: 'tasks', detail: 'Capture a thought before it slips away.' },
  { page: 'timetable', title: 'Timetable', icon: 'timetable', detail: 'Give your priorities a place in the day.' },
  { page: 'chat', title: 'Assistant', icon: 'chat', detail: 'Ask what’s next across your workspace.' },
]
</script>

<template>
  <main class="landing">
    <header>
      <strong class="sora tracking-widest">SYFU</strong>
      <RouterLink to="/dashboard" class="inline-flex items-center gap-2">Open workspace <Icon name="arrowUpRight" /></RouterLink>
    </header>
    <div class="hero">
      <div class="intro">
        <h1>Take control<br />of your <em>time.</em></h1>
        <p>One workspace for your plans, projects and ideas.</p>
        <RouterLink to="/dashboard" class="act primary inline-flex gap-5 items-center">Get Started <Icon name="arrowUpRight" /></RouterLink>
      </div>
      <div class="dial" aria-hidden="true">
        <svg viewBox="0 0 360 360" fill="none">
          <circle cx="180" cy="180" r="143" stroke="currentColor" stroke-opacity=".25"/>
          <path d="M180 37a143 143 0 0 1 143 143" stroke="var(--color-accent)" stroke-width="24" />
          <path v-for="i in 60" :key="i" :transform="'rotate(' + i*6 + ' 180 180)'"
            :d="i%5 ? 'M180 56v6' : 'M180 56v16'" stroke="currentColor" :opacity="i%5 ? .35 : 1" />
          <path d="M107 140L180 180L268 125" stroke="currentColor" stroke-width="5" stroke-linecap="round"/>
          <path d="M180 180L145 293" stroke="var(--color-accent)" stroke-width="2"/>
          <circle cx="180" cy="180" r="6" fill="var(--color-accent)" />
        </svg>
      </div>
    </div>
    <RouterLink v-for="f in features" :key="f.page" :to="'/dashboard/'+f.page" class="feature">
      <Icon :name="f.icon" :size="20" class="text-accent" />
      <h2>{{ f.title }}</h2><p>{{ f.detail }}</p>
    </RouterLink>
  </main>
</template>
<style scoped>
.landing {
  display: grid; grid-template-columns: var(--tracks); gap: var(--gap);
  max-width: var(--measure); margin: auto; padding: 0 var(--gutter) var(--gutter);
}
header, .hero { grid-column: 1/-1; align-items: center }
header { display: flex; justify-content: space-between; height: var(--header); font-size: 14px }
.hero, .feature { background: var(--surface); border: 1px solid var(--divider); border-radius: var(--radius-panel) }
.hero { display: grid; grid-template-columns: 1.2fr 1fr; min-height: 57dvh }
.intro { padding: clamp(24px,5vw,76px) }
h1 { font: 400 clamp(48px,6.6vw,106px)/1 var(--display); letter-spacing: -.07em }
em { font-family: Georgia,serif; color: var(--color-accent); letter-spacing: -.05em }
p { color: var(--color-zinc-400); line-height: 1.6 }
.intro p { margin: 24px 0 }
.intro a { padding: 13px 22px }
.dial { background-image: radial-gradient(var(--divider) 1px,transparent 1px); background-size: 16px 16px }
svg { width: min(100%,520px); margin: auto }
.feature { grid-column: span 4; padding: var(--inset); font-size: 14px }
.feature:hover { border-color: var(--color-accent) }
h2 { font: 400 22px var(--display); letter-spacing: -.04em; margin: 18px 0 4px }
@media(max-width:1023px) { .landing { --tracks: repeat(3,minmax(0,1fr)) } .feature { grid-column: span 1 } }
@media(max-width:760px) {
  .hero { grid-template-columns: 1fr }
  .feature { grid-column: 1/-1 }
  svg { max-height: 240px }
}
</style>
