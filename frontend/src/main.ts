import { createApp } from 'vue'
import { MotionPlugin } from 'motion-v'
import './style.css'
import './layout.css'
import './motion.css'
import { glide, reveal } from './lib/motion'
import App from './App.vue'
import Landing from './Landing.vue'
import { createWebHashHistory, createRouter } from 'vue-router'
import Dashboard from './pages/Dashboard.vue'
import '@fontsource/sora'
import '@fontsource/sora/600.css'
import '@fontsource/sora/800.css'
import '@fontsource/space-grotesk'

const routes = [
  { path: '/', component: Landing },
  {
    path: '/dashboard/:section(home|jobs|projects|tasks|agendas|timetable|memory|settings|chat|timeline|analytics|suggestions|youtube|google)?',
    component: Dashboard,
  },
]

export const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

const app = createApp(App)

app.directive('glide', glide)
app.directive('reveal', reveal)
app.use(MotionPlugin)
app.use(router)
import { boot, desktop } from './lib/desktop'
if (!desktop) app.mount('#app')
else
  boot()
    .then((ready) => {
      if (ready) app.mount('#app')
    })
    .catch(() => {
      document.body.textContent =
        'Could not open your workspace. Check local storage permissions and restart SYFU.'
    })
