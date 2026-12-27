import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  build: {
    target: 'es2022',
    sourcemap: false,
    chunkSizeWarningLimit: 850,
    rolldownOptions: { input: { desktop: 'index.html', pocket: 'pocket.html' } },
  },
})
