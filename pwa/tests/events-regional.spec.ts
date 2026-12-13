import {
  getEventsByYear,
  getRegionalAdvancement,
  getRegionalRankings,
  getStatus,
} from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import events2025 from './mocks/data/events/2025.json' with { type: 'json' };
import regionalAdvancement2025 from './mocks/data/regional_advancement/2025.json' with { type: 'json' };
import regionalRankings2025 from './mocks/data/regional_advancement/2025/rankings.json' with { type: 'json' };
import status from './mocks/data/status.json' with { type: 'json' };

test.describe('/events/regional/2025', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(
      getRegionalRankings,
      { path: { year: 2025 } },
      regionalRankings2025,
    );
    await mockTba(
      getRegionalAdvancement,
      { path: { year: 2025 } },
      regionalAdvancement2025,
    );
    await mockTba(getEventsByYear, { path: { year: 2025 } }, events2025);
    await gotoHydrated(page, '/events/regional/2025');
  });

  test('shows how the top-ranked team qualified', async ({ page }) => {
    await expect(
      page.getByText('Engineering Inspiration Award at Pinnacles'),
    ).toBeVisible();
  });

  test('leaves low-ranked teams unrendered until filtered', async ({
    page,
  }) => {
    await expect(
      page.getByRole('link', { name: '9493', exact: true }),
    ).toHaveCount(0);
  });

  test('shows a low-ranked team when filtered by its number', async ({
    page,
  }) => {
    await page.getByLabel('Filter by team number').fill('9493');

    await expect(
      page.getByRole('link', { name: '9493', exact: true }),
    ).toBeVisible();
  });

  test('shows no results for an unknown team number', async ({ page }) => {
    await page.getByLabel('Filter by team number').fill('999999');

    await expect(page.getByText('No results.')).toBeVisible();
  });

  test('hides qualified teams when showing only unqualified teams', async ({
    page,
  }) => {
    await page.getByRole('button', { name: 'Not qualified' }).click();

    await expect(
      page.getByRole('link', { name: '4481', exact: true }),
    ).toHaveCount(0);
  });

  test('leaves pre-pool years out of the year selector', async ({ page }) => {
    await page.getByRole('button', { name: '2025' }).click();

    await expect(page.getByRole('menuitem', { name: '2024' })).toHaveCount(0);
  });
});

test('/events/regional stays on the regional rankings page', async ({
  page,
  mockTba,
}) => {
  await mockTba(getRegionalRankings, { path: { year: 2026 } }, []);
  await gotoHydrated(page, '/events/regional');

  await expect(
    page.getByRole('heading', { name: /Regional Pool Rankings/ }),
  ).toBeVisible();
});

test('/events/regional/2024 shows the not found page', async ({
  page,
  mockTba,
}) => {
  await mockTba(getStatus, {}, status);
  await gotoHydrated(page, '/events/regional/2024');

  await expect(page.getByText('Error 404 - Page Not Found')).toBeVisible();
});
