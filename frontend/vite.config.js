var _a, _b, _c;
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';
// Local development uses host ports. Compose supplies service endpoints explicitly.
var proxyTarget = (_a = process.env.VITE_PROXY_TARGET) !== null && _a !== void 0 ? _a : 'http://127.0.0.1:8000';
var biProxyTarget = (_b = process.env.VITE_BI_PROXY_TARGET) !== null && _b !== void 0 ? _b : 'http://127.0.0.1:8010';
var workspaceProxyTarget = (_c = process.env.VITE_WORKSPACE_PROXY_TARGET) !== null && _c !== void 0 ? _c : 'http://127.0.0.1:8020';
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
                timeout: 240000,
                proxyTimeout: 240000,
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
                timeout: 600000,
                proxyTimeout: 600000,
            },
            '/health': {
                target: proxyTarget,
                changeOrigin: true,
            },
        },
    },
});
