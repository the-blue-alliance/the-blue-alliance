import { defineConfig, devices } from '@playwright/test';

/**
 * See https://playwright.dev/docs/test-configuration.
 */
export default defineConfig({
  testDir: './tests',
  /* Run tests in files in parallel */
  fullyParallel: true,
  /* Fail the build on CI if you accidentally left test.only in the source code. */
  forbidOnly: !!process.env.CI,
  /* Retry on CI only */
  retries: process.env.CI ? 2 : 0,
  /* Reporter to use. See https://playwright.dev/docs/test-reporters */
  reporter: process.env.CI ? [['list'], ['github'], ['blob']] : [['line']],
  /* Shared settings for all the projects below. See https://playwright.dev/docs/api/class-testoptions. */
  use: {
    /* Base URL to use in actions like `await page.goto('/')`. */
    baseURL: 'http://localhost:3000',

    /* Collect trace when retrying the failed test. See https://playwright.dev/docs/trace-viewer */
    trace: 'on-first-retry',

    /* A service worker that takes control mid-test bypasses page.route, so hangRequests and other page-level mocks stop applying */
    serviceWorkers: 'block',
  },

  /* Configure projects for major browsers */
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
      grepInvert: /(mobile)/,
    },
    /* Test against mobile viewports. */
    {
      name: 'Mobile Chrome',
      use: { ...devices['iPhone 15'], defaultBrowserType: 'chromium' },
      grep: /(mobile)/,
    },
  ],

  /* Run build and run prod server before starting the tests */
  webServer: {
    command:
      'cross-env NODE_ENV=production node --import ./tests/mocks/ssrPreload.ts ./server.js',
    // A static file, so the readiness check never renders a page or calls the TBA API
    url: 'http://localhost:3000/robots.txt',
    reuseExistingServer: !process.env.CI,
    stderr: 'pipe',
  },
});
