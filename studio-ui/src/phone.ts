// Intentionally separate from desktop state, settings, and the control API.
import { createApp } from 'vue'
import Receiver from './components/Receiver.vue'
const key = window.location.hash.slice(1)
history.replaceState(null, '', location.pathname)
createApp(Receiver, { ticket: key }).mount('#pocket')
