import { defineConfig } from 'vite'
import { fileURLToPath } from 'node:url'

export default defineConfig({
  optimizeDeps: { include: ['maplibre-gl'] },
  build: {
    rollupOptions: {
      input: {
        dashboard: fileURLToPath(new URL('./index.html', import.meta.url)),
        report: fileURLToPath(new URL('./report.html', import.meta.url)),
      },
    },
  },
})
