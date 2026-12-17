import { getTeamsSimple } from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';

test.describe('/teams/2', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(getTeamsSimple, { path: { page_num: 2 } }, []);
    await mockTba(getTeamsSimple, { path: { page_num: 3 } }, []);
    await gotoHydrated(page, '/teams/2');
  });

  test('labels the selected page by team number range', async ({ page }) => {
    await expect(page.getByRole('combobox')).toContainText('1000s');
  });

  test('does not use the raw page number as the selector label', async ({
    page,
  }) => {
    await expect(page.getByRole('combobox')).not.toHaveText(/^2$/);
  });
});

test.describe('/teams', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(getTeamsSimple, { path: { page_num: 0 } }, []);
    await mockTba(getTeamsSimple, { path: { page_num: 1 } }, []);
    await gotoHydrated(page, '/teams');
  });

  test('labels the first page by team number range', async ({ page }) => {
    await expect(page.getByRole('combobox')).toContainText('1-999');
  });

  test('shows multiple page ranges when the selector opens', async ({
    page,
  }) => {
    await page.getByRole('combobox').click();

    await expect(
      page.getByRole('listbox').getByRole('option').nth(3),
    ).toBeInViewport();
  });
});
