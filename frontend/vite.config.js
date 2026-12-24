import { defineConfig } from 'vite'

const local = {
  host: '127.0.0.1', port: 5173, strictPort: true,
  proxy: { '/api/': { target: 'http://127.0.0.1:8000', ws: true, rewrite: path => path.slice(4) } }
}
export default defineConfig({server: local, preview: local})
