import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';

// Local development uses host ports. Compose supplies service endpoints explicitly.
const proxyTarget = process.env.VITE_PROXY_TARGET ?? 'http://127.0.0.1:8000';
const biProxyTarget = process.env.VITE_BI_PROXY_TARGET ?? 'http://127.0.0.1:8010';
const workspaceProxyTarget = process.env.VITE_WORKSPACE_PROXY_TARGET ?? 'http://127.0.0.1:8020';

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 5173,
    host: true,
    allowedHosts: ['host.docker.internal'],
    proxy: {
      '/api/bi': {
        target: biProxyTarget,
        changeOrigin: true,
        timeout: 240_000,
        proxyTimeout: 240_000,
      },
      '/api/workspace': {
        target: workspaceProxyTarget,
        changeOrigin: true,
      },
      // Proxy API requests to the FastAPI backend
      '/api': {
        target: proxyTarget,
        changeOrigin: true,
        // Proxy timeouts need to be generous for long-running agent tasks
        timeout: 600_000,
        proxyTimeout: 600_000,
      },
      '/health': {
        target: proxyTarget,
        changeOrigin: true,
      },
    },
  },
});
