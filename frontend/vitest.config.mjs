import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

// .mjs, not .ts: `next build` type-checks every .ts file here, and its module
// settings cannot read vitest's types.
export default defineConfig({
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  // tsconfig keeps JSX as it is, for Next.js. Tests need it compiled.
  esbuild: { jsx: 'automatic' },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    restoreMocks: true,
    unstubGlobals: true,
  },
});
