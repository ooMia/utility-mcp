import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
export default defineConfig({
  plugins: [react()],
  server: {
    fs: {deny: ["**/.env*", "**/*.{crt,pem}", "**/.git/**", "**/*.toml", "**/*.db*", "**/*.sqlite*", "**/graft/**", "**/.lab/**", "**/data/**"]},
    proxy: {
      '^(/v2/preview/[^/]+)?/api/': {
        target: 'http://127.0.0.1:' + (process.env.API_PORT || '8000'),
        rewrite: (p) => p.replace(/^\/v2\/preview\/[^/]+/, ''),
      },
    },
  },
})
