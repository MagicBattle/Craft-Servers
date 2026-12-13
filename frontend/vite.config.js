import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    // the python api runs on 8000, this makes /api work like it's the same site
    proxy: { '/api': { target: 'http://127.0.0.1:8000', ws: true } },
  },
})
