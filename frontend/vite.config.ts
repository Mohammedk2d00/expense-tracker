import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development, "npm run dev" serves the app on :5173 and forwards /api calls to FastAPI on :8000.
// In production, FastAPI serves the built files itself (see the end of main.py), so no proxy is needed.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
