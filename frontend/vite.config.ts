import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 1277,
    proxy: {
      '/api': {
        // 默认走本机后端；容器内由 compose 注入 VITE_PROXY_TARGET=http://backend:8100
        target: process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:8100',
        changeOrigin: true,
      },
    },
  },
})
