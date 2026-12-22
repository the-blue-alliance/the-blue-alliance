import { getEvent } from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import event2024mil from './mocks/data/event/2024mil.json' with { type: 'json' };

test.describe('/suggest/event/video', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(getEvent, { path: { event_key: '2024mil' } }, event2024mil);
    await gotoHydrated(page, '/suggest/event/video?event_key=2024mil');
  });

  test('links to the selected event', async ({ page }) => {
    await expect(
      page.getByRole('link', { name: '2024 Milstein Division' }),
    ).toHaveAttribute('href', '/event/2024mil');
  });

  test('explains the match ID format', async ({ page }) => {
    await expect(
      page.getByRole('heading', { name: 'Match IDs' }),
    ).toBeVisible();
  });

  test('prompts a signed-out user to sign in', async ({ page }) => {
    await page
      .getByRole('textbox', { name: 'YouTube playlist URL' })
      .fill(
        'https://www.youtube.com/playlist?list=PLLDODAGuIHqNRyZPxoHlvwMsJYP79ptCv',
      );
    await page.getByRole('button', { name: 'Load Playlist' }).click();

    await expect(
      page.getByRole('heading', { name: 'Sign in to suggest videos' }),
    ).toBeVisible();
  });
});

test.describe('/suggest/event/video with a pre-filled link', () => {
  test.beforeEach(async ({ mockTba }) => {
    await mockTba(getEvent, { path: { event_key: '2024mil' } }, event2024mil);
  });

  test('fills the match ID for a video given in the link', async ({ page }) => {
    await gotoHydrated(
      page,
      '/suggest/event/video?event_key=2024mil&videos=qm10:MQ0VNzIvHx0',
    );

    await expect(
      page.getByRole('textbox', { name: 'Match ID for youtu.be/MQ0VNzIvHx0' }),
    ).toHaveValue('qm10');
  });

  test('skips malformed videos in the link', async ({ page }) => {
    await gotoHydrated(
      page,
      '/suggest/event/video?event_key=2024mil&videos=qm9,qm10:MQ0VNzIvHx0,qm11:short',
    );

    await expect(
      page.getByRole('heading', { name: 'Videos to suggest (1)' }),
    ).toBeVisible();
  });

  test('links each video given in the link', async ({ page }) => {
    await gotoHydrated(
      page,
      '/suggest/event/video?event_key=2024mil&videos=qm10:MQ0VNzIvHx0,qm11:pRaKQ0yCLJY',
    );

    await expect(page.getByRole('link', { name: /^youtu\.be/ })).toHaveText([
      'youtu.be/MQ0VNzIvHx0',
      'youtu.be/pRaKQ0yCLJY',
    ]);
  });

  test('replaces the videos when the link changes without a reload', async ({
    page,
  }) => {
    await gotoHydrated(
      page,
      '/suggest/event/video?event_key=2024mil&videos=qm10:MQ0VNzIvHx0',
    );
    await page.evaluate(() =>
      window.history.pushState(
        {},
        '',
        '/suggest/event/video?event_key=2024mil&videos=qm11:pRaKQ0yCLJY',
      ),
    );

    await expect(
      page.getByRole('textbox', { name: /^Match ID for/ }),
    ).toHaveValue('qm11');
  });
});
