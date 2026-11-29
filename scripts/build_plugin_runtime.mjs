import { build } from '../desktop/node_modules/vite/dist/node/index.js';
import { fileURLToPath } from 'node:url';
const root = fileURLToPath(new URL('../', import.meta.url));
await build({configFile:false,root,define:{"process.env.NODE_ENV":JSON.stringify("production")},build:{outDir:'packages/web-sdk/runtime',emptyOutDir:true,target:'es2022',minify:true,lib:{entry:'packages/web-sdk/panel.tsx',formats:['es'],fileName:()=> 'panel.js',cssFileName:'panel'},rollupOptions:{output:{inlineDynamicImports:true}}}});
