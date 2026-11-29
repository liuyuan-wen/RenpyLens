# React text browser

The same text browser opens in an embedded page or a separate window. `frontend/main.tsx` uses the shared UI and Web SDK. `plugin.py` implements the text measurement service declared in the manifest. Its TypeScript declarations are in `frontend/services.d.ts`.

From the development kit root, run `pnpm install` and `pnpm --filter renpylens-react-panel-example build`. The build writes the panel under `panel/`.
