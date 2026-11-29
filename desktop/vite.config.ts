import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
// Concurrent app/replay servers must not replace each other's optimized chunks.
const developmentCache = {
  name:'renpylens-development-cache',
  config(config: { server?: { port?: number } }, environment: { command: string }) {
    if (environment.command === 'serve') {
      return { cacheDir:`node_modules/.vite-desktop/${config.server?.port ?? 1420}` };
    }
  },
};
export default defineConfig({plugins:[developmentCache,react(),tailwindcss()], clearScreen:false,
  resolve:{dedupe:['react','react-dom','lucide-react','@tanstack/react-query','@tanstack/react-virtual','@renpylens/ui','@renpylens/web-sdk']},
  server:{port:1420,strictPort:true}, envPrefix:['VITE_','TAURI_'], build:{target:'es2022'}});
