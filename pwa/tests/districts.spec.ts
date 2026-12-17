import {
  getDistrictAdvancement,
  getDistrictTeamsKeys,
  getDistrictsByYear,
} from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated, hangRequests } from './helpers';
import ont2024Advancement from './mocks/data/district/2024ont/advancement.json' with { type: 'json' };
import ont2024TeamKeys from './mocks/data/district/2024ont/teams/keys.json' with { type: 'json' };
import districts2024 from './mocks/data/districts/2024.json' with { type: 'json' };

test.describe('/districts/2024', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(getDistrictsByYear, { path: { year: 2024 } }, districts2024);
    await mockTba(
      getDistrictTeamsKeys,
      { path: { district_key: '2024ont' } },
      ont2024TeamKeys,
    );
    await mockTba(
      getDistrictAdvancement,
      { path: { district_key: '2024ont' } },
      ont2024Advancement,
    );
    await gotoHydrated(page, '/districts/2024');
  });

  ['DCMP Cutoff', 'CMP Cutoff'].forEach((name) => {
    test(`shows the ${name} column`, async ({ page }) => {
      await expect(
        page.getByRole('columnheader', { name, exact: true }),
      ).toBeVisible();
    });
  });

  test('shows six district table columns', async ({ page }) => {
    await expect(page.getByRole('columnheader')).toHaveCount(6);
  });

  test('shows six values in each district row', async ({ page }) => {
    await expect(page.getByRole('row').nth(1).getByRole('cell')).toHaveCount(6);
  });

  (
    [
      ['team count', 1],
      ['DCMP cutoff', 3],
      ['CMP cutoff', 5],
    ] as const
  ).forEach(([name, index]) => {
    test(`shows the ${name} for each district`, async ({ page }) => {
      await expect(
        page.getByRole('row').nth(1).getByRole('cell').nth(index),
      ).toHaveText(/^(\d+|-)$/);
    });
  });
});

test('shows placeholders while district details load', async ({
  page,
  mockTba,
}) => {
  await mockTba(getDistrictsByYear, { path: { year: 2024 } }, districts2024);
  await hangRequests(page, /\/district\/[^/]+\/(advancement|teams\/keys)$/);

  await gotoHydrated(page, '/districts/2024');

  await expect(page.locator('[data-slot="skeleton"]').first()).toBeVisible();
});
