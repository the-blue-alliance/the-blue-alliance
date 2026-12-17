import { getEventsByYear, getStatus } from '~/api/tba/read';

import { expect, test } from './fixtures';
import events2026 from './mocks/data/events/2026.json' with { type: 'json' };
import status from './mocks/data/status.json' with { type: 'json' };

test('hydrates when the viewer is on a different date than the server', async ({
  page,
  mockTba,
}) => {
  await mockTba(getStatus, {}, { ...status, current_season: 2026 });
  await mockTba(getEventsByYear, { path: { year: 2026 } }, events2026);
  const pageErrors: Error[] = [];
  page.on('pageerror', (error) => pageErrors.push(error));
  // Every event is in the future for this viewer, but not for the server
  await page.clock.setFixedTime(new Date('2000-01-01T12:00:00Z'));

  await page.goto('/webcasts');
  await expect(page.locator('body[data-hydrated]')).toBeVisible();

  await expect(page.getByRole('heading', { name: 'Upcoming' })).toHaveCount(1);
  await expect(page.getByRole('heading', { name: 'Past' })).toHaveCount(0);
  expect(pageErrors).toHaveLength(0);
});
