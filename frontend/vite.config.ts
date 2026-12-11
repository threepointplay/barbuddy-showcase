import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'
import { loopbackOrigin } from './src/api/origin.ts'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'BARBUDDY_')
  const localServer = {
    host: '127.0.0.1',
    proxy: {
      '/api': {
        target: loopbackOrigin(
          env.BARBUDDY_API_PROXY || 'http://127.0.0.1:8000',
        ),
        changeOrigin: true,
        ws: true,
      },
    },
  }
  return {
    plugins: [react()],
    server: localServer,
    preview: localServer,
    test: {
      environment: 'jsdom',
      setupFiles: './src/tests/setup.ts',
      include: ['src/tests/**/*.test.{ts,tsx}'],
      clearMocks: true,
    },
  }
})
