import {
  getDistrictAdvancement,
  getDistrictEvents,
  getDistrictHistory,
  getDistrictRankings,
  getDistrictTeams,
  getDistrictTeamsKeys,
  getEventsByYear,
  getInsightsV2YearDistrict,
} from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated, hangRequests, recordRequests } from './helpers';
import fim2016Events from './mocks/data/district/2016fim/events.json' with { type: 'json' };
import fim2024Advancement from './mocks/data/district/2024fim/advancement.json' with { type: 'json' };
import fim2024Events from './mocks/data/district/2024fim/events.json' with { type: 'json' };
import fim2024Rankings from './mocks/data/district/2024fim/rankings.json' with { type: 'json' };
import fim2024Teams from './mocks/data/district/2024fim/teams.json' with { type: 'json' };
import fim2024TeamKeys from './mocks/data/district/2024fim/teams/keys.json' with { type: 'json' };
import fimHistory from './mocks/data/district/fim/history.json' with { type: 'json' };
import fim2024Insights from './mocks/data/insights/2024/district/fim.json' with { type: 'json' };

test.beforeEach(async ({ mockTba }) => {
  await mockTba(
    getDistrictHistory,
    { path: { district_abbreviation: 'fim' } },
    fimHistory,
  );
});

test('past-year district championship tab stops polling', async ({
  page,
  mockTba,
}) => {
  await mockTba(getEventsByYear, { path: { year: 2019 } }, []);
  await page.clock.install();

  const requestUrls = recordRequests(page);
  const firstEventsRequest = page.waitForRequest((request) =>
    request.url().includes('/api/v3/events/2019'),
  );

  await gotoHydrated(page, '/district/fim/2019');
  await page.getByRole('tab', { name: 'Champs' }).click();
  await firstEventsRequest;

  const eventsRequestCount = requestUrls.filter((url) =>
    url.includes('/api/v3/events/2019'),
  ).length;
  await page.clock.fastForward('03:00');
  await page.waitForTimeout(500);

  expect(
    requestUrls.filter((url) => url.includes('/api/v3/events/2019')),
  ).toHaveLength(eventsRequestCount);
});

test.describe('/district/fim/2024 header', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(
      getDistrictEvents,
      { path: { district_key: '2024fim' } },
      fim2024Events,
    );
    await mockTba(
      getDistrictTeamsKeys,
      { path: { district_key: '2024fim' } },
      fim2024TeamKeys,
    );
    await mockTba(
      getDistrictRankings,
      { path: { district_key: '2024fim' } },
      fim2024Rankings,
    );
    await gotoHydrated(page, '/district/fim/2024');
  });

  [['Rankings'], ['Events'], ['Teams'], ['Champs'], ['Insights']].forEach(
    ([tabName]) => {
      test(`shows the ${tabName} tab`, async ({ page }) => {
        await expect(page.getByRole('tab', { name: tabName })).toBeVisible();
      });
    },
  );

  [['511 teams'], ['27 events']].forEach(([summary]) => {
    test(`shows ${summary} below the title`, async ({ page }) => {
      await expect(page.getByText(summary, { exact: true })).toBeVisible();
    });
  });

  test('links to the District Championship below the title', async ({
    page,
  }) => {
    await expect(
      page.getByRole('link', { name: 'District Championship' }),
    ).toHaveAttribute('href', '/event/2024micmp');
  });

  test('links to all-time insights from the year selector', async ({
    page,
  }) => {
    await page.getByRole('button', { name: '2024' }).click();

    await expect(
      page.getByRole('menuitem', { name: 'Insights' }),
    ).toHaveAttribute('href', '/district/fim/insights');
  });

  test('shows the championship tracker in the Champs tab', async ({ page }) => {
    await page.getByRole('tab', { name: 'Champs' }).click();

    await expect(page.getByText('All Rankings')).toBeVisible();
  });
});

test.describe('/district/fim/2024 rankings', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(
      getDistrictRankings,
      { path: { district_key: '2024fim' } },
      fim2024Rankings,
    );
    await mockTba(
      getDistrictAdvancement,
      { path: { district_key: '2024fim' } },
      fim2024Advancement,
    );
    await gotoHydrated(page, '/district/fim/2024');
  });

  test('shows the Advancement column', async ({ page }) => {
    await expect(
      page.getByRole('columnheader', { name: 'Advancement' }),
    ).toBeVisible();
  });

  test('shows an advancement status for qualifying teams', async ({ page }) => {
    const advancementStatuses = await page
      .locator('tbody tr td:last-child')
      .allTextContents();

    expect(advancementStatuses.some((status) => status.trim().length > 0)).toBe(
      true,
    );
  });

  test('uses recognized advancement status labels', async ({ page }) => {
    const advancementStatuses = await page
      .locator('tbody tr td:last-child')
      .allTextContents();
    const allowedStatus = /^$|^DCMP$|^Declined (CMP|DCMP)$|^[A-Z]/;

    expect(
      advancementStatuses.every((status) => allowedStatus.test(status.trim())),
    ).toBe(true);
  });
});

test.describe('/district/fim/2024 teams tab', () => {
  test('does not request the full team list on page load', async ({ page }) => {
    const requestUrls = recordRequests(page);

    await gotoHydrated(page, '/district/fim/2024');
    await page.waitForLoadState('networkidle');

    expect(
      requestUrls.filter((url) => /\/district\/2024fim\/teams(\?|$)/.test(url)),
    ).toHaveLength(0);
  });

  test('shows a placeholder while the teams load', async ({ page }) => {
    await hangRequests(page, /\/api\/v3\/district\/2024fim\/teams(\?|$)/);

    await gotoHydrated(page, '/district/fim/2024#teams');

    await expect(
      page.getByRole('status', { name: 'Loading teams' }),
    ).toBeVisible();
  });

  test('lists district teams once they load', async ({ page, mockTba }) => {
    await mockTba(
      getDistrictTeamsKeys,
      { path: { district_key: '2024fim' } },
      fim2024TeamKeys,
    );
    await mockTba(
      getDistrictTeams,
      { path: { district_key: '2024fim' } },
      fim2024Teams,
    );
    await gotoHydrated(page, '/district/fim/2024#teams');

    await expect(page.getByRole('link', { name: /^33 - / })).toBeVisible();
  });
});

test.describe('district page tabs and the URL hash', () => {
  test('clicking a tab puts it in the hash', async ({ page }) => {
    await gotoHydrated(page, '/district/fim/2024');
    await page.getByRole('tab', { name: 'Teams' }).click();
    await expect(page).toHaveURL(/#teams$/);
  });

  test('opens the tab named by the hash on load', async ({ page }) => {
    await gotoHydrated(page, '/district/fim/2024#events');
    await expect(page.getByRole('tab', { name: 'Events' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
  });
});

test('insights tab shows district leaderboards', async ({ page, mockTba }) => {
  await mockTba(
    getInsightsV2YearDistrict,
    { path: { year: 2024, district_abbreviation: 'fim' } },
    fim2024Insights,
  );
  await gotoHydrated(page, '/district/fim/2024#insights');
  await expect(
    page.getByRole('heading', { name: 'Leaderboards' }),
  ).toBeVisible();
});

test('events tab labels 2016 weeks the way the events list does', async ({
  page,
  mockTba,
}) => {
  await mockTba(
    getDistrictEvents,
    { path: { district_key: '2016fim' } },
    fim2016Events,
  );
  await gotoHydrated(page, '/district/fim/2016#events');

  await expect(
    page.getByRole('row').filter({ hasText: 'Southfield' }),
  ).toContainText('Week 1');
});

test('events tab total leaves out championship divisions', async ({
  page,
  mockTba,
}) => {
  await mockTba(
    getDistrictEvents,
    { path: { district_key: '2024fim' } },
    fim2024Events,
  );
  await gotoHydrated(page, '/district/fim/2024#events');

  await expect(
    page.getByRole('row', { name: 'Total 27 Events' }),
  ).toBeVisible();
});
