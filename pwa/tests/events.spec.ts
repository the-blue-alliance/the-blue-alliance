import { getEventsByYear } from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import { mockPage } from './mocks/pages';

test.use({ tbaStrict: true });

test('/events/2025 drops the parent event name from division rows', async ({
  page,
  mockTba,
}) => {
  await mockPage(mockTba, '/events/2025');
  await mockTba(getEventsByYear, { path: { year: 2025 } });

  await page.goto('/events/2025');

  await expect(
    page.getByRole('link', { name: 'Mercury Division', exact: true }),
  ).toBeVisible();
});

test.describe('/events/2025', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockPage(mockTba, '/events/2025');
    await gotoHydrated(page, '/events/2025');
  });

  test('lists championship divisions immediately after Einstein Field', async ({
    page,
  }) => {
    const einsteinRow = page
      .locator('table')
      .filter({ hasText: 'Einstein Field' })
      .first()
      .getByRole('row')
      .filter({
        has: page.getByRole('link', { name: 'Einstein Field', exact: true }),
      });

    await expect(
      einsteinRow.locator('xpath=following-sibling::tr[1]'),
    ).toContainText('Archimedes Division');
  });

  test('hides the webcast column (mobile)', async ({ page }) => {
    await expect(
      page.getByRole('columnheader', { name: 'Webcast' }),
    ).toHaveCount(0);
  });

  test('shows the webcast column on desktop', async ({ page }) => {
    await expect(
      page.getByRole('columnheader', { name: 'Webcast' }).first(),
    ).toBeVisible();
  });

  test('preloads an event team list when its link is hovered', async ({
    page,
  }) => {
    const teamsRequest = page.waitForRequest((request) =>
      request.url().includes('/api/v3/event/2025cmptx/teams'),
    );

    await page
      .getByRole('link', { name: 'Einstein Field', exact: true })
      .hover();

    expect((await teamsRequest).url()).toContain(
      '/api/v3/event/2025cmptx/teams',
    );
  });

  test('opens the regional rankings from the district selector', async ({
    page,
  }) => {
    await page.getByRole('combobox').filter({ hasText: 'All Events' }).click();
    await page.getByRole('option', { name: 'Regional Events' }).click();

    await expect(page).toHaveURL('/events/regional/2025');
  });
});

test('/events/2024 leaves Regional Events out of the district selector', async ({
  page,
  mockTba,
}) => {
  await mockPage(mockTba, '/events/2024');
  await gotoHydrated(page, '/events/2024');
  await page.getByRole('combobox').filter({ hasText: 'All Events' }).click();

  await expect(
    page.getByRole('option', { name: 'Regional Events' }),
  ).toHaveCount(0);
});

test.describe('/events', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockPage(mockTba, '/events');
    await gotoHydrated(page, '/events');
  });

  test('labels the district selector as All Events', async ({ page }) => {
    await expect(
      page.getByRole('combobox').filter({ hasText: 'All Events' }),
    ).toBeVisible();
  });
});

test('/events/pnw redirects to the current-season district page', async ({
  page,
  mockTba,
}) => {
  await mockPage(mockTba, '/events/pnw');
  await page.goto('/events/pnw');

  await expect(page).toHaveURL('/district/pnw');
});

test('/events/pnw/2024 redirects to that year of the district page', async ({
  page,
  mockTba,
}) => {
  await mockPage(mockTba, '/events/pnw/2024');
  await page.goto('/events/pnw/2024');

  await expect(page).toHaveURL('/district/pnw/2024');
});

test('opens the current season from the mobile menu on a past year mobile', async ({
  page,
  mockTba,
}) => {
  await mockPage(mockTba, '/events/2024');
  await gotoHydrated(page, '/events/2024');
  await page.getByRole('button', { name: 'Toggle Menu' }).click();
  await page.getByRole('link', { name: 'Events', exact: true }).click();

  await expect(page).toHaveURL(/\/events$/);
});
