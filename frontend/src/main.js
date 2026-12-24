import { createApp } from 'vue'
import { createPinia } from 'pinia'
import './style.css'
import App from './App.vue'
import { initPopoverTooltips, vTooltip } from './utils/tooltip'

initPopoverTooltips()

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
app.directive('tooltip', vTooltip)
app.mount('#app')
