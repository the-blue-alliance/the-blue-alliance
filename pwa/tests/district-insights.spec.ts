import {
  getDistrictHistory,
  getDistrictInsights,
  getStatus,
} from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import fimHistory from './mocks/data/district/fim/history.json' with { type: 'json' };
import fimInsights from './mocks/data/district/fim/insights.json' with { type: 'json' };
import status from './mocks/data/status.json' with { type: 'json' };

test.describe('/district/fim/insights', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(
      getDistrictHistory,
      { path: { district_abbreviation: 'fim' } },
      fimHistory,
    );
    await mockTba(
      getDistrictInsights,
      { path: { district_abbreviation: 'fim' } },
      fimInsights,
    );
    await gotoHydrated(page, '/district/fim/insights');
  });

  test('shows the all-time district insights heading', async ({ page }) => {
    await expect(
      page.getByRole('heading', { name: 'FIRST in Michigan Insights' }),
    ).toBeVisible();
  });

  test('shows event leaderboards from the former stats page', async ({
    page,
  }) => {
    await page.getByRole('tab', { name: 'Events' }).click();

    await expect(page.getByText('Most District Seasons')).toBeVisible();
  });
});

test('retired district stats URL is not found', async ({ page, mockTba }) => {
  await mockTba(getStatus, {}, status);
  await gotoHydrated(page, '/district/fim/stats');

  await expect(
    page.getByRole('heading', { name: 'Error 404 - Page Not Found' }),
  ).toBeVisible();
});
