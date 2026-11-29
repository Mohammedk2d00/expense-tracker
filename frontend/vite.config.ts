import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development, "npm run dev" serves the app on :5173 and forwards /api calls to FastAPI on :8000.
// In production, FastAPI serves the built files itself (see the end of main.py), so no proxy is needed.
// BASE_PATH=/expenses npm run build  -> the app expects to live at /expenses/ (the server build)
export default defineConfig({
  base: process.env.BASE_PATH ? `${process.env.BASE_PATH.replace(/\/$/, '')}/` : '/',
  plugins: [react()],
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
