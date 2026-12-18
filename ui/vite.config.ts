import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const JACK = process.env.JACK_BACKEND ?? 'ws://127.0.0.1:8775'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: { '/ws': { target: JACK, ws: true } },
  },
})
