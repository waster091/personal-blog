// Vite 配置：构建前端、生成版本文件，并代理本地 API 请求。
import { fileURLToPath, URL } from 'node:url'
import { randomUUID } from 'node:crypto'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'

// 同一次构建中的前端代码和版本文件使用相同标识。
const version = randomUUID()

export default defineConfig({
  define: { __SITE_VERSION__: JSON.stringify(version) },
  plugins: [
    {
      name: 'site-version',
      apply: 'build',
      generateBundle() {
        this.emitFile({ type: 'asset', fileName: 'version.json', source: JSON.stringify({ version }) })
      },
    },
    vue(),
    vueDevTools(),
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
  proxy: {
    '/api': 'http://127.0.0.1:8000',
  },
},
})
