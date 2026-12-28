import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    port: 5187,
    strictPort: true,
    proxy: {
      '/api/realtime/ws': { target: 'ws://127.0.0.1:8001', ws: true },
      '/api': 'http://127.0.0.1:8001'
    }
  }
})
