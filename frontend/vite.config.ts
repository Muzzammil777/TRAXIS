import { defineConfig } from 'vite'
import { fileURLToPath } from 'node:url'

const build = process.env.RENDER_GIT_COMMIT || process.env.TRAXIS_BUILD_SHA || 'local'

export default defineConfig({
  define: { 'import.meta.env.VITE_BUILD_SHA': JSON.stringify(build) },
  plugins: [{
    name: 'traxis-release',
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: 'version.json', source: JSON.stringify({ build }) })
    },
  }],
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
