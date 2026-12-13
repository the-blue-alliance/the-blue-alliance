import type { Page } from '@playwright/test';

import { type Sponsor, getEventsByYear, getSponsors } from '~/api/tba/read';

import { type MockTba, expect, test } from './fixtures';
import { gotoHydrated, recordRequests } from './helpers';

test.use({ tbaStrict: true });

test.beforeEach(async ({ page, mockTba }) => {
  await mockTba(getEventsByYear, { path: { year: 2026 } });
  await mockTba(getEventsByYear, { path: { year: 2027 } });
  await gotoHydrated(page, '/');
});

// Navbar

test('navbar logo link is visible', async ({ page }) => {
  await expect(page.locator('nav')).toBeVisible();
  await expect(
    page.getByRole('link', {
      name: 'The Blue Alliance Logo The Blue Alliance',
    }),
  ).toBeVisible();
});

test('navbar nav links are visible', async ({ page }) => {
  await expect(page.getByRole('link', { name: 'myTBA' })).toBeVisible();
  await expect(
    page.getByRole('link', { name: 'Events', exact: true }),
  ).toBeVisible();
  await expect(page.getByRole('link', { name: 'Teams' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'GameDay' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Insights' })).toBeVisible();
});

test('navbar search button is visible', async ({ page }) => {
  await expect(
    page.getByRole('button', { name: 'Search teams and events...' }),
  ).toBeVisible();
});

[700, 960, 1165].forEach((width) => {
  test.describe(`navbar at ${width}px wide`, () => {
    test.use({ viewport: { width, height: 800 } });

    test('keeps the account menu button fully on screen', async ({ page }) => {
      await expect(
        page.getByRole('button', { name: 'Account menu' }),
      ).toBeInViewport({ ratio: 1 });
    });
  });
});

// (mobile) Navbar

test('(mobile) navbar logo link is visible', async ({ page }) => {
  await expect(page.locator('nav')).toBeVisible();
  await expect(
    page.getByRole('link', {
      name: 'The Blue Alliance Logo The Blue Alliance',
    }),
  ).toBeVisible();
});

test('(mobile) navbar shows a toggle menu button instead of nav links', async ({
  page,
}) => {
  await expect(page.getByRole('button', { name: 'Toggle Menu' })).toBeVisible();
  await expect(
    page.getByRole('link', { name: 'Events', exact: true }),
  ).not.toBeVisible();
});

test('(mobile) navbar search button is visible', async ({ page }) => {
  await expect(page.getByRole('button', { name: 'Search' })).toBeVisible();
});

// This Week's Events
// commented out while we figure out how to stub/mock properly

// test("this week's events table is visible", async ({ page }) => {
//   await expect(
//     page.getByRole('heading', { name: "This Week's Events" }),
//   ).toBeVisible();
//   await expect(page.getByRole('table')).toBeVisible();
//   await expect(page.getByRole('columnheader', { name: 'Event' })).toBeVisible();
//   await expect(
//     page.getByRole('columnheader', { name: 'Webcast' }),
//   ).toBeVisible();
//   await expect(page.getByRole('columnheader', { name: 'Dates' })).toBeVisible();
// });

// test("this week's events table rows link to event pages", async ({ page }) => {
//   const firstEventLink = page.getByRole('table').getByRole('link').first();
//   await expect(firstEventLink).toBeVisible();
//   const href = await firstEventLink.getAttribute('href');
//   expect(href).toMatch(/^\/event\//);
// });

// Footer

test('footer links are present', async ({ page }) => {
  const footer = page.getByRole('contentinfo');
  await expect(footer.getByRole('link', { name: 'GitHub' })).toBeVisible();
  await expect(footer.getByRole('link', { name: 'About us' })).toBeVisible();
  await expect(footer.getByRole('link', { name: 'Donate' })).toBeVisible();
  await expect(footer.getByRole('link', { name: 'Contact' })).toBeVisible();
  await expect(
    footer.getByRole('link', { name: 'Privacy Policy' }),
  ).toBeVisible();
  await expect(
    footer.getByRole('link', { name: 'API Documentation' }),
  ).toBeVisible();
});

test('navbar profile menu button is visible', async ({ page }) => {
  await expect(
    page.getByRole('button', { name: 'Account menu' }),
  ).toBeVisible();
});

const ANDYMARK_SPONSOR = {
  name: 'AndyMark',
  url: 'https://www.andymark.com/',
  logo_style: 'wordmark',
  logo_url:
    'https://www.thebluealliance.com/images/sponsors/andymark-on-light.png',
  logo_url_dark:
    'https://www.thebluealliance.com/images/sponsors/andymark-on-dark.png',
} satisfies Sponsor;

// Resolves once this navigation has received the mocked sponsors.
async function gotoWithSponsors(
  page: Page,
  mockTba: MockTba,
  sponsors: Sponsor[],
) {
  await mockTba(getSponsors, {}, { sponsors });
  const sponsorsResponse = page.waitForResponse('**/api/v3/sponsors**');
  await page.goto('/');
  await page.locator('body[data-hydrated]').waitFor();
  await sponsorsResponse;
}

test('footer links to the platinum sponsor', async ({ page, mockTba }) => {
  await gotoWithSponsors(page, mockTba, [ANDYMARK_SPONSOR]);

  await expect(
    page.locator('footer').getByRole('link', { name: 'AndyMark' }),
  ).toBeVisible();
});

for (const [colorScheme, logo] of [
  ['light', ANDYMARK_SPONSOR.logo_url],
  ['dark', ANDYMARK_SPONSOR.logo_url_dark],
] as const) {
  test(`footer shows the ${colorScheme}-mode sponsor logo`, async ({
    page,
    mockTba,
  }) => {
    await page.emulateMedia({ colorScheme });
    await gotoWithSponsors(page, mockTba, [ANDYMARK_SPONSOR]);

    const visible = page
      .locator('footer')
      .getByRole('link', { name: 'AndyMark' })
      .locator('img:visible');
    await expect(visible).toHaveCount(1);
    await expect(visible).toHaveAttribute('src', logo);
  });
}

test('footer fits three sponsors on one line above the data credit', async ({
  page,
  mockTba,
}) => {
  const nameOnly = {
    logo_style: 'wordmark',
    logo_url: null,
    logo_url_dark: null,
  };
  await page.setViewportSize({ width: 1200, height: 800 });
  await gotoWithSponsors(page, mockTba, [
    ANDYMARK_SPONSOR,
    {
      ...nameOnly,
      name: 'Quillfeather Robotics',
      url: 'https://example.com/q',
    },
    { ...nameOnly, name: 'Ironbark Machining', url: 'https://example.com/i' },
  ]);

  const credit = page
    .locator('footer span')
    .filter({ hasText: 'Thanks to our platinum sponsors' });
  await expect(
    credit.getByRole('link', { name: 'Ironbark Machining' }),
  ).toBeVisible();
  const creditBox = await credit.first().boundingBox();
  const dataBox = await page
    .locator('footer p')
    .filter({ hasText: 'Data from' })
    .boundingBox();
  if (!creditBox || !dataBox) {
    throw new Error('footer credit or data line is not laid out');
  }

  expect(creditBox.height).toBeLessThan(30);
  expect(dataBox.y).toBeGreaterThanOrEqual(creditBox.y + creditBox.height);
});

test('footer omits the sponsor credit when there are no sponsors', async ({
  page,
  mockTba,
}) => {
  await gotoWithSponsors(page, mockTba, []);

  await expect(page.locator('footer')).not.toContainText('platinum sponsor');
});

test('nav popup portal is not mounted while the menu is closed', async ({
  page,
}) => {
  await page.locator('body[data-hydrated]').waitFor();

  await expect(
    page.locator('[data-slot="navigation-menu-viewport"]'),
  ).toHaveCount(0);
});

test.describe('hamburger menu (narrow viewport)', () => {
  test.use({ viewport: { width: 500, height: 800 } });

  test('does not open on hover', async ({ page }) => {
    await gotoHydrated(page, '/');

    const trigger = page.getByRole('button', { name: 'Toggle Menu' });
    await trigger.hover();
    await page.waitForTimeout(400);

    await expect(
      page.locator('[data-slot="navigation-menu-viewport"]'),
    ).toHaveCount(0);
  });

  test('opens on click and fully unmounts on second click', async ({
    page,
  }) => {
    await gotoHydrated(page, '/');

    const trigger = page.getByRole('button', { name: 'Toggle Menu' });
    await trigger.click();

    const viewport = page.locator('[data-slot="navigation-menu-viewport"]');
    await expect(viewport).toHaveCount(1);
    await expect(viewport.getByRole('link').first()).toBeVisible();

    await trigger.click();
    await expect(
      page.locator('[data-slot="navigation-menu-viewport"]'),
    ).toHaveCount(0);
  });

  test('credits the platinum sponsor at the bottom of the menu', async ({
    page,
    mockTba,
  }) => {
    await gotoWithSponsors(page, mockTba, [ANDYMARK_SPONSOR]);

    await page.getByRole('button', { name: 'Toggle Menu' }).click();

    await expect(
      page
        .locator('[data-slot="navigation-menu-viewport"]')
        .getByRole('link', { name: 'AndyMark' }),
    ).toBeVisible();
  });

  test('omits the sponsor credit when there are no sponsors', async ({
    page,
    mockTba,
  }) => {
    await gotoWithSponsors(page, mockTba, []);

    await page.getByRole('button', { name: 'Toggle Menu' }).click();

    const viewport = page.locator('[data-slot="navigation-menu-viewport"]');
    await expect(viewport.getByRole('link').first()).toBeVisible();
    await expect(viewport).not.toContainText('platinum sponsor');
  });
});

const MOCK_SEARCH_INDEX = {
  teams: [{ key: 'frc254', nickname: 'The Cheesy Poofs' }],
  events: [{ key: '2024casj', name: 'Silicon Valley Regional' }],
};

test('search dialog opens while search_index is still loading', async ({
  page,
}) => {
  let releaseSearchIndex!: () => void;
  const searchIndexGate = new Promise<void>((resolve) => {
    releaseSearchIndex = resolve;
  });

  await page.route('**/api/v3/search_index**', async (route) => {
    await searchIndexGate;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_SEARCH_INDEX),
    });
  });

  await gotoHydrated(page, '/');

  const searchButton = page.getByRole('button', {
    name: 'Search teams and events...',
  });
  await expect(searchButton).toBeVisible();
  await expect(searchButton).toBeEnabled();
  await searchButton.click();

  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();

  const input = dialog.getByPlaceholder('Search teams and events...');
  await expect(input).toBeEnabled();
  await expect(dialog.getByTestId('search-index-loading')).toBeVisible();

  releaseSearchIndex();

  await expect(dialog.getByTestId('search-index-loading')).toBeHidden();
  await input.fill('254');
  await expect(dialog.getByText('254 - The Cheesy Poofs')).toBeVisible();
});

test('search trigger stays enabled while search_index is pending', async ({
  page,
}) => {
  let releaseSearchIndex!: () => void;
  const searchIndexGate = new Promise<void>((resolve) => {
    releaseSearchIndex = resolve;
  });

  await page.route('**/api/v3/search_index**', async (route) => {
    await searchIndexGate;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_SEARCH_INDEX),
    });
  });

  await gotoHydrated(page, '/');

  const searchButton = page.getByRole('button', {
    name: 'Search teams and events...',
  });
  await expect(searchButton).toBeEnabled();
  releaseSearchIndex();
});

test('(mobile) loads the page without downloading the search index', async ({
  page,
}) => {
  const requestUrls = recordRequests(page);

  await page.reload();
  await page.locator('body[data-hydrated]').waitFor();
  await page.waitForLoadState('networkidle');

  expect(
    requestUrls.filter((url) => url.includes('/api/v3/search_index')),
  ).toHaveLength(0);
});

test('requests the search index when the pointer reaches search', async ({
  page,
}) => {
  // Keep the cursor off the search control so a remount under the pointer
  // cannot intend search before this test does.
  await page.mouse.move(0, 0);

  const searchIndexUrls = recordRequests(page, 'search_index');

  await gotoHydrated(page, '/');
  expect(searchIndexUrls).toEqual([]);

  await page.getByRole('button', { name: /Search teams and events/ }).hover();

  await expect.poll(() => searchIndexUrls.length).toBe(1);
  expect(searchIndexUrls[0]).toContain('search_index');
});

test('(mobile) opening search focuses the input', async ({ page }) => {
  await gotoHydrated(page, '/');

  const searchButton = page.getByRole('button', { name: 'Search' });
  await searchButton.click();

  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();

  const input = dialog.getByPlaceholder('Search teams and events...');
  await expect(input).toBeFocused();
});

// The theme selector lives in the navbar profile menu as a
// light/dark/system radio group.
async function selectTheme(page: Page, name: 'Light' | 'Dark' | 'System') {
  await page.getByRole('button', { name: 'Account menu' }).click();
  await page.getByRole('menuitemradio', { name }).click();
  // Radio selection keeps the menu open; close it before interacting
  // with the page underneath
  await page.keyboard.press('Escape');
}

test.describe('Theme selection', () => {
  test.beforeEach(async ({ page }) => {
    await page.evaluate(() => localStorage.removeItem('theme'));
    await page.reload();
    await page.locator('body[data-hydrated]').waitFor();
  });

  test('selecting Dark applies dark mode', async ({ page }) => {
    const html = page.locator('html');
    await selectTheme(page, 'Dark');
    await expect(html).toHaveClass(/dark/);
  });

  test('selecting Light switches back from dark mode', async ({ page }) => {
    const html = page.locator('html');
    await selectTheme(page, 'Dark');
    await expect(html).toHaveClass(/dark/);

    await selectTheme(page, 'Light');
    await expect(html).not.toHaveClass(/dark/);
  });

  test('theme persists across page reload', async ({ page }) => {
    const html = page.locator('html');
    await selectTheme(page, 'Dark');
    await expect(html).toHaveClass(/dark/);

    await page.reload();

    await expect(html).toHaveClass(/dark/);
  });

  test('theme persists after navigation', async ({ page }) => {
    const html = page.locator('html');
    await selectTheme(page, 'Dark');
    await expect(html).toHaveClass(/dark/);

    await page
      .locator('footer')
      .getByRole('link', { name: 'About us' })
      .click();
    await page.waitForURL('/about');

    await expect(html).toHaveClass(/dark/);
  });
});

test('production build does not render TanStack devtools', async ({ page }) => {
  await page.locator('body[data-hydrated]').waitFor();

  await expect(page.locator('[class*="TanStackRouterDevtools"]')).toHaveCount(
    0,
  );
  await expect(page.locator('.tsqd-open-btn-container')).toHaveCount(0);
});

test.describe('an hour after kickoff', () => {
  test.use({ now: '2027-01-09T18:00:00Z' });

  test('server-rendered page says kickoff is happening now', async ({
    page,
  }) => {
    await page.route('**/*.js', (route) => route.abort());
    await page.reload();

    await expect(
      page.getByText('Kickoff 2027 is happening now!'),
    ).toBeVisible();
  });
});
