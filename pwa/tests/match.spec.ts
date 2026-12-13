import { getEvent, getMatch } from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import event2024mil from './mocks/data/event/2024mil.json' with { type: 'json' };
import event2026cmptx from './mocks/data/event/2026cmptx.json' with { type: 'json' };
import event2026nysu from './mocks/data/event/2026nysu.json' with { type: 'json' };
import match2024milF1m2 from './mocks/data/match/2024mil_f1m2.json' with { type: 'json' };
import match2026cmptxF1m1 from './mocks/data/match/2026cmptx_f1m1.json' with { type: 'json' };
import match2026nysuPm5 from './mocks/data/match/2026nysu_pm5.json' with { type: 'json' };

test.describe('/match/2026cmptx_f1m1 videos', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(
      getEvent,
      { path: { event_key: '2026cmptx' } },
      event2026cmptx,
    );
    await mockTba(
      getMatch,
      { path: { match_key: '2026cmptx_f1m1' } },
      match2026cmptxF1m1,
    );
    await page.addInitScript(() => {
      window.requestIdleCallback = (callback) => {
        window.addEventListener(
          'test-run-idle-callbacks',
          () =>
            callback({
              didTimeout: false,
              timeRemaining: () => 50,
            }),
          { once: true },
        );
        return 1;
      };
      window.cancelIdleCallback = () => {};
    });

    await gotoHydrated(page, '/match/2026cmptx_f1m1');
  });

  test('shows video placeholders before the browser is idle', async ({
    page,
  }) => {
    await expect(page.getByTestId('youtube-embed-placeholder')).toHaveCount(2);
  });

  test('does not load video players before the browser is idle', async ({
    page,
  }) => {
    await expect(page.locator('iframe[src*="youtube.com/embed"]')).toHaveCount(
      0,
    );
  });

  test('loads video players when the browser becomes idle', async ({
    page,
  }) => {
    await page.evaluate(() => {
      window.dispatchEvent(new Event('test-run-idle-callbacks'));
    });

    await expect(page.locator('iframe[src*="youtube.com/embed"]')).toHaveCount(
      2,
    );
  });

  test('preserves the video layout when players load', async ({ page }) => {
    const placeholderBoxes = await page
      .getByTestId('youtube-embed-placeholder')
      .evaluateAll((elements) =>
        elements.map((element) => element.getBoundingClientRect().toJSON()),
      );

    await page.evaluate(() => {
      window.dispatchEvent(new Event('test-run-idle-callbacks'));
    });

    const playerBoxes = await page
      .locator('iframe[src*="youtube.com/embed"]')
      .evaluateAll((elements) =>
        elements.map((element) => element.getBoundingClientRect().toJSON()),
      );
    expect(playerBoxes).toEqual(placeholderBoxes);
  });
});

(
  [
    // TODO: re-enable after 2015 events are regrabbed with snake_case remap
    // (prod currently serves camelCase alliance keys until then).
    // ['2015 match', '/match/2015nyny_qm1'],
    ['2024 match', '/match/2024mil_f1m2', event2024mil, match2024milF1m2],
  ] as const
).forEach(([name, path, event, match]) => {
  test(`shows the score breakdown for a ${name}`, async ({ page, mockTba }) => {
    await mockTba(getEvent, { path: { event_key: event.key } }, event);
    await mockTba(getMatch, { path: { match_key: match.key } }, match);
    await gotoHydrated(page, path);

    await expect(page.getByRole('table').first()).toBeVisible();
  });
});

test('renders a practice match page', async ({ page, mockTba }) => {
  await mockTba(getEvent, { path: { event_key: '2026nysu' } }, event2026nysu);
  await mockTba(
    getMatch,
    { path: { match_key: '2026nysu_pm5' } },
    match2026nysuPm5,
  );
  await page.goto('/match/2026nysu_pm5');

  await expect(
    page.getByRole('heading', { name: /Practice 5/ }).first(),
  ).toBeVisible();
});
