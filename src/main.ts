import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createHead } from '@unhead/vue/client'
import { router, prefetchRoutes  } from '@/app/router'
import App from '@/app/App.vue'
import { PressEffectPlugin } from '@/directives/pressEffect'
import { useThemeStore } from '@/stores/theme'
import '@/styles/main.scss'

const app = createApp(App)
const pinia = createPinia()
const head = createHead()

app.use(pinia)
app.use(head)
app.use(PressEffectPlugin)
app.use(router)

useThemeStore()

app.mount('#app')

router.isReady().then(() => prefetchRoutes())