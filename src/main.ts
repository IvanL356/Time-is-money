import App from '@/app/App.vue'
import { router } from '@/app/router'
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createHead } from '@unhead/vue/client'
import { PressEffectPlugin } from '@/directives/pressEffect'
import '@/styles/main.scss'

const app = createApp(App)
const head = createHead()

app.use(createPinia())
app.use(head)
app.use(PressEffectPlugin)
app.use(router)
app.mount('#app')