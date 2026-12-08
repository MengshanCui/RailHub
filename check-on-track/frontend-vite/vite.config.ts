import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',  // 明确使用 IPv4 地址
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''), // 路径重写
        secure: false,  // 开发环境禁用 SSL 验证
        ws: true,       // 启用 WebSocket 代理
        configure: (proxy) => { // 添加调试日志
          proxy.on('error', (err) => {
            console.log('[Proxy Error]:', err)
          })
          proxy.on('proxyReq', (proxyReq) => {
            console.log('[Proxy Request]:', proxyReq.method, proxyReq.path)
          })
        }
      }
    }
  }
})