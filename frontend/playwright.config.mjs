import { defineConfig, devices } from '@playwright/test';

const PORT = 3210;

// Tests the production build: run `npm run build` first. The API is made up
// (see e2e/api.ts), so nothing else needs to be running.
export default defineConfig({
  testDir: './e2e',
  // The same pictures on every system, so they must have no text in them.
  snapshotPathTemplate: '{testDir}/pictures/{arg}{ext}',
  // A test that only passes the second time is a problem to look at.
  retries: 0,
  forbidOnly: !!process.env.CI,
  workers: 1,
  timeout: 60_000,
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'phone', use: { ...devices['Pixel 7'] }, testMatch: 'accessibility.spec.ts' },
  ],
  webServer: {
    command: `npm run start -- -p ${PORT}`,
    url: `http://localhost:${PORT}/login`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
