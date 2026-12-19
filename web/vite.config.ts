import { defineConfig } from 'vite'

export default defineConfig({
  server: {
    host: '127.0.0.1',
    port: Number(process.env.WEB_PORT || 5173),
    proxy: { '/api': 'http://127.0.0.1:' + (process.env.API_PORT || '8000') },
  },
})
