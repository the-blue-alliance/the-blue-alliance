import { getEvent, getEventMedia } from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import event2026necmp from './mocks/data/event/2026necmp.json' with { type: 'json' };
import event2026necmpMedia from './mocks/data/event/2026necmp/media.json' with { type: 'json' };

test.describe('/suggest/event/media', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(
      getEvent,
      { path: { event_key: '2026necmp' } },
      event2026necmp,
    );
    await mockTba(
      getEventMedia,
      { path: { event_key: '2026necmp' } },
      event2026necmpMedia,
    );
    await gotoHydrated(page, '/suggest/event/media?event_key=2026necmp');
  });

  test('shows the selected event', async ({ page }) => {
    await expect(page.getByText(/^2026 .*New England/).first()).toBeVisible();
  });

  test('advertises YouTube videos', async ({ page }) => {
    await expect(
      page.getByText('YouTube videos', { exact: true }),
    ).toBeVisible();
  });

  test('advertises SmugMug albums', async ({ page }) => {
    await expect(
      page.getByText('SmugMug albums', { exact: true }),
    ).toBeVisible();
  });

  test('shows existing event media', async ({ page }) => {
    await expect(
      page.getByRole('heading', { name: /^Existing Media \(\d+\)$/ }),
    ).toBeVisible();
  });

  test('prompts a signed-out user to sign in', async ({ page }) => {
    await page
      .getByRole('textbox', { name: 'Media URL' })
      .fill('https://www.youtube.com/watch?v=pRaKQ0yCLJY');
    await page.getByRole('button', { name: 'Add Media' }).click();

    await expect(
      page.getByRole('heading', { name: 'Sign in to suggest media' }),
    ).toBeVisible();
  });
});

test.describe('/suggest/event/media with a pre-filled link', () => {
  test.beforeEach(async ({ mockTba }) => {
    await mockTba(
      getEvent,
      { path: { event_key: '2026necmp' } },
      event2026necmp,
    );
    await mockTba(
      getEventMedia,
      { path: { event_key: '2026necmp' } },
      event2026necmpMedia,
    );
  });

  test('fills the media URL given in the link', async ({ page }) => {
    await gotoHydrated(
      page,
      '/suggest/event/media?event_key=2026necmp&media_url=https://youtu.be/pRaKQ0yCLJY',
    );

    await expect(page.getByRole('textbox', { name: 'Media URL' })).toHaveValue(
      'https://youtu.be/pRaKQ0yCLJY',
    );
  });
});
