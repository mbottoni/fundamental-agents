import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

// .mjs, not .ts: TypeScript checks every .ts file here, and this project's
// module settings cannot read the types of vitest/config.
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
