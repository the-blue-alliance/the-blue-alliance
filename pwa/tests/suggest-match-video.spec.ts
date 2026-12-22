import { getEvent, getMatch } from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import event2024mil from './mocks/data/event/2024mil.json' with { type: 'json' };
import match2024milF1m2 from './mocks/data/match/2024mil_f1m2.json' with { type: 'json' };

test.describe('/suggest/match/video', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(getEvent, { path: { event_key: '2024mil' } }, event2024mil);
    await mockTba(
      getMatch,
      { path: { match_key: '2024mil_f1m2' } },
      match2024milF1m2,
    );
    await gotoHydrated(page, '/suggest/match/video?match_key=2024mil_f1m2');
  });

  test('links to the selected match', async ({ page }) => {
    await expect(page.getByRole('link', { name: 'Finals 2' })).toHaveAttribute(
      'href',
      '/match/2024mil_f1m2',
    );
  });

  test('links to the playlist form for the event', async ({ page }) => {
    await expect(
      page.getByRole('link', { name: 'Add them all at once' }),
    ).toHaveAttribute('href', '/suggest/event/video?event_key=2024mil');
  });

  test('shows the videos already on the match', async ({ page }) => {
    await expect(
      page.getByRole('heading', {
        name: /^Videos on The Blue Alliance \(\d+\)$/,
      }),
    ).toBeVisible();
  });

  test('prompts a signed-out user to sign in', async ({ page }) => {
    await page
      .getByRole('textbox', { name: 'YouTube URL' })
      .fill('https://www.youtube.com/watch?v=MQ0VNzIvHx0');
    await page.getByRole('button', { name: 'Add Video' }).click();

    await expect(
      page.getByRole('heading', { name: 'Sign in to suggest videos' }),
    ).toBeVisible();
  });
});

test.describe('/suggest/match/video with a pre-filled link', () => {
  test.beforeEach(async ({ mockTba }) => {
    await mockTba(getEvent, { path: { event_key: '2024mil' } }, event2024mil);
    await mockTba(
      getMatch,
      { path: { match_key: '2024mil_f1m2' } },
      match2024milF1m2,
    );
  });

  test('fills the YouTube URL given in the link', async ({ page }) => {
    await gotoHydrated(
      page,
      '/suggest/match/video?match_key=2024mil_f1m2&youtube_url=https://youtu.be/MQ0VNzIvHx0',
    );

    await expect(
      page.getByRole('textbox', { name: 'YouTube URL' }),
    ).toHaveValue('https://youtu.be/MQ0VNzIvHx0');
  });

  test('leaves the YouTube URL blank when the link gives a number', async ({
    page,
  }) => {
    await gotoHydrated(
      page,
      '/suggest/match/video?match_key=2024mil_f1m2&youtube_url=123',
    );

    await expect(
      page.getByRole('textbox', { name: 'YouTube URL' }),
    ).toHaveValue('');
  });
});
