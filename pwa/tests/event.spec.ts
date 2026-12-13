import type { Page } from '@playwright/test';

import {
  getEvent,
  getEventAlliances,
  getEventAwards,
  getEventCoprs,
  getEventMatches,
  getEventRankings,
  getEventTeamMedia,
  getEventTeams,
} from '~/api/tba/read';

import { type MockTba, expect, test } from './fixtures';
import {
  delayRequests,
  gotoHydrated,
  hangRequests,
  recordRequests,
} from './helpers';
import mil2024 from './mocks/data/event/2024mil.json' with { type: 'json' };
import mil2024Alliances from './mocks/data/event/2024mil/alliances.json' with { type: 'json' };
import mil2024Awards from './mocks/data/event/2024mil/awards.json' with { type: 'json' };
import mil2024Coprs from './mocks/data/event/2024mil/coprs.json' with { type: 'json' };
import mil2024Matches from './mocks/data/event/2024mil/matches.json' with { type: 'json' };
import mil2024Rankings from './mocks/data/event/2024mil/rankings.json' with { type: 'json' };
import mil2024TeamMedia from './mocks/data/event/2024mil/team_media.json' with { type: 'json' };
import mil2024Teams from './mocks/data/event/2024mil/teams.json' with { type: 'json' };

async function stubMilEvent(mockTba: MockTba) {
  await mockTba(getEvent, { path: { event_key: '2024mil' } }, mil2024);
}

async function stubMilMatches(mockTba: MockTba) {
  await stubMilEvent(mockTba);
  await mockTba(
    getEventMatches,
    { path: { event_key: '2024mil' } },
    mil2024Matches,
  );
}

async function stubMilAlliances(mockTba: MockTba) {
  await mockTba(
    getEventAlliances,
    { path: { event_key: '2024mil' } },
    mil2024Alliances,
  );
}

async function stubMilRankings(mockTba: MockTba) {
  await mockTba(
    getEventRankings,
    { path: { event_key: '2024mil' } },
    mil2024Rankings,
  );
}

async function stubMilCoprs(mockTba: MockTba) {
  await mockTba(
    getEventCoprs,
    { path: { event_key: '2024mil' } },
    mil2024Coprs,
  );
}

test('fetches Nexus event data in the browser', async ({ page, mockTba }) => {
  await stubMilEvent(mockTba);
  const nexusRequests = recordRequests(page, '/nexus_info');

  await gotoHydrated(page, '/event/2024mil');

  await expect.poll(() => nexusRequests.length).toBeGreaterThan(0);
});

test('shows the qualification matches while event teams are still loading', async ({
  page,
  mockTba,
}) => {
  await stubMilMatches(mockTba);
  await hangRequests(page, /\/api\/v3\/event\/2024mil\/teams(\?|$)/);

  await page.goto('/event/2024mil');

  await expect(
    page.getByRole('heading', { name: 'Qualification Matches' }),
  ).toBeVisible();
});

test('shows a team count placeholder while event teams are loading', async ({
  page,
  mockTba,
}) => {
  await stubMilEvent(mockTba);
  await hangRequests(page, /\/api\/v3\/event\/2024mil\/teams(\?|$)/);

  await gotoHydrated(page, '/event/2024mil');

  await expect(
    page.getByRole('status', { name: 'Loading team count' }),
  ).toBeVisible();
});

[
  ['insights success rates', '/game_stats'],
  ['component OPRs', '/coprs'],
  ['team media', '/team_media'],
  ['team statuses', '/teams/statuses'],
  ['team colors', 'api.frc-colors.com'],
].forEach(([name, path]) => {
  test(`does not request ${name} on page load`, async ({ page, mockTba }) => {
    await stubMilMatches(mockTba);
    const requestUrls = recordRequests(page);

    await gotoHydrated(page, '/event/2024mil');
    await page.waitForLoadState('networkidle');

    expect(requestUrls.filter((url) => url.includes(path))).toHaveLength(0);
  });
});

test('requests insights success rates when the pointer reaches the Insights tab', async ({
  page,
  mockTba,
}) => {
  await stubMilMatches(mockTba);
  await gotoHydrated(page, '/event/2024mil');
  const gameStatsRequest = page.waitForRequest((request) =>
    request.url().includes('/game_stats'),
  );

  await page.getByRole('tab', { name: 'Insights' }).hover();

  expect((await gameStatsRequest).url()).toContain('/game_stats');
});

test('requests team media when the Teams tab opens', async ({
  page,
  mockTba,
}) => {
  await stubMilMatches(mockTba);
  await gotoHydrated(page, '/event/2024mil');
  const teamMediaRequest = page.waitForRequest((request) =>
    request.url().includes('/team_media'),
  );

  await page.getByRole('tab', { name: /^Teams/ }).click();

  expect((await teamMediaRequest).url()).toContain('/team_media');
});

test('does not request regional pool points for a district event', async ({
  page,
}) => {
  const poolPointsRequests = recordRequests(
    page,
    '/regional_champs_pool_points',
  );

  await gotoHydrated(page, '/event/2024mawor');
  await page.waitForLoadState('networkidle');

  expect(poolPointsRequests).toEqual([]);
});

test('does not request district points for a regional', async ({ page }) => {
  const districtPointsRequests = recordRequests(page, '/district_points');

  await gotoHydrated(page, '/event/2024casj');
  await page.waitForLoadState('networkidle');

  expect(districtPointsRequests).toEqual([]);
});

test('shows the event name while awards are still loading', async ({
  page,
  mockTba,
}) => {
  await stubMilEvent(mockTba);
  await hangRequests(page, /\/api\/v3\/event\/[^/]+\/awards/);

  await page.goto('/event/2024mil');

  await expect(page.locator('h1')).toBeVisible();
});

test.describe('/event/2024mil', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await stubMilMatches(mockTba);
    await stubMilAlliances(mockTba);
    await stubMilRankings(mockTba);
    await stubMilCoprs(mockTba);
    await gotoHydrated(page, '/event/2024mil');
  });

  test('focuses the match dialog when it opens', async ({ page }) => {
    await page.getByRole('link', { name: 'Quals 1', exact: true }).click();

    await expect(page.locator('[data-slot="dialog-content"]')).toBeFocused();
  });

  test('hides qualification matches until expanded mobile', async ({
    page,
  }) => {
    await expect(
      page.getByRole('link', { name: 'Quals 1', exact: true }),
    ).toBeHidden();
  });

  test('shows qualification matches after expanding mobile', async ({
    page,
  }) => {
    await page.locator('[data-toc-bar]').waitFor();
    await page
      .getByRole('button', { name: /^Show all \d+ qualification matches$/ })
      .click();

    await expect(
      page.getByRole('link', { name: 'Quals 1', exact: true }),
    ).toBeVisible();
  });

  test('disables the results table of contents on the Rankings tab mobile', async ({
    page,
  }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();

    await expect(
      page.getByRole('button', { name: 'Qualification Matches', exact: true }),
    ).toBeDisabled();
  });

  test('enables the results table of contents again after returning to Results mobile', async ({
    page,
  }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();
    await page.getByRole('tab', { name: 'Results' }).click();

    await expect(
      page.getByRole('button', { name: 'Qualification Matches', exact: true }),
    ).toBeEnabled();
  });

  test('labels the rank column as a sorting control', async ({ page }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();

    await expect(
      page.getByRole('columnheader').first().getByRole('button'),
    ).toHaveAccessibleName(/Rank/);
  });

  test('offers ascending rank order before sorting', async ({ page }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();

    await expect(
      page.getByRole('columnheader').first().getByRole('button'),
    ).toHaveAttribute('title', 'Sort ascending');
  });

  test('shows rank one first before sorting', async ({ page }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();

    await expect(
      page.getByRole('row').locator('td:first-child').first(),
    ).toHaveText('1');
  });

  test('offers descending rank order after sorting ascending', async ({
    page,
  }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();

    const rankHeader = page
      .getByRole('columnheader')
      .first()
      .getByRole('button');
    await rankHeader.click();

    await expect(rankHeader).toHaveAttribute('title', 'Sort descending');
  });

  test('keeps rank one first after sorting ascending', async ({ page }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();

    await page.getByRole('columnheader').first().getByRole('button').click();

    await expect(
      page.getByRole('row').locator('td:first-child').first(),
    ).toHaveText('1');
  });

  test('offers clearing rank order after sorting descending', async ({
    page,
  }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();

    const rankHeader = page
      .getByRole('columnheader')
      .first()
      .getByRole('button');
    await rankHeader.click();
    await rankHeader.click();

    await expect(rankHeader).toHaveAttribute('title', 'Clear sort');
  });

  test('restores the original row order after clearing rank order', async ({
    page,
  }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();

    const rankHeader = page
      .getByRole('columnheader')
      .first()
      .getByRole('button');
    await rankHeader.click();
    await rankHeader.click();

    await expect(
      page.getByRole('row').locator('td:first-child').first(),
    ).not.toHaveText('1');
  });

  test('explains the alliance captain mark on the Rankings tab', async ({
    page,
  }) => {
    await page.getByRole('tab', { name: 'Rankings' }).click();

    await expect(page.getByRole('list', { name: 'Key' })).toContainText(
      'Alliance captain',
    );
  });

  test('shows the event insights chart when the Insights tab opens', async ({
    page,
  }) => {
    await page.getByRole('tab', { name: 'Insights' }).click();

    await expect(page.locator('svg.recharts-surface')).toBeVisible();
  });

  test('draws insights chart dots at full size as soon as they appear', async ({
    page,
  }) => {
    const firstRadius = await page.evaluate(() => {
      const tab = [...document.querySelectorAll('[role="tab"]')].find(
        (el) => el.textContent?.trim() === 'Insights',
      );
      (tab as HTMLElement).click();
      return new Promise<number>((resolve) => {
        const check = () => {
          const dot = document.querySelector('[data-testid^="dot-"]');
          if (dot) {
            resolve(Number(dot.getAttribute('r')));
          } else {
            requestAnimationFrame(check);
          }
        };
        requestAnimationFrame(check);
      });
    });

    expect(firstRadius).toBeGreaterThan(4);
  });

  test('shows a tooltip when hovering a dot on the insights chart', async ({
    page,
  }) => {
    await page.getByRole('tab', { name: 'Insights' }).click();
    await page
      .locator('[data-testid^="hover-area-"]')
      .first()
      .hover({ force: true });

    await expect(page.locator('.recharts-tooltip-wrapper')).toBeVisible();
  });

  test('selects a tab whose content is still loading', async ({ page }) => {
    // Hold back the lazily loaded Insights chart so its tab suspends
    await delayRequests(page, /coprScatterChart/, 3000);
    await page.getByRole('tab', { name: /^Teams/ }).click();
    await page.getByRole('tab', { name: 'Insights' }).click();

    await expect(page.getByRole('tab', { name: 'Insights' })).toHaveAttribute(
      'aria-selected',
      'true',
      { timeout: 1000 },
    );
  });

  test('links to the Match13 event page', async ({ page }) => {
    await expect(page.getByRole('link', { name: 'Match13' })).toHaveAttribute(
      'href',
      'https://www.match13.com/event/2024mil',
    );
  });

  test('links to the match video playlist form', async ({ page }) => {
    await expect(
      page.getByRole('link', { name: 'Add Match Videos' }),
    ).toHaveAttribute('href', '/suggest/event/video?event_key=2024mil');
  });
});

test('shows the closest team when hovering overlapping insights chart dots', async ({
  page,
}) => {
  await gotoHydrated(page, '/event/2026new#insights');
  await page.getByTestId('dot-frc4206').hover({ force: true });

  await expect(page.locator('.recharts-tooltip-wrapper')).toContainText('4206');
});

test('defers the animated tab indicator until a tab changes', async ({
  page,
  mockTba,
}) => {
  await stubMilEvent(mockTba);
  const scriptUrls: string[] = [];
  page.on('request', (request) => {
    if (request.resourceType() === 'script') {
      scriptUrls.push(request.url());
    }
  });

  await gotoHydrated(page, '/event/2024mil');

  expect(scriptUrls.some((url) => url.includes('animatedTabIndicator'))).toBe(
    false,
  );
});

test('loads the animated tab indicator when a tab changes', async ({
  page,
  mockTba,
}) => {
  await stubMilEvent(mockTba);
  await stubMilRankings(mockTba);
  await gotoHydrated(page, '/event/2024mil');

  const indicatorRequest = page.waitForRequest((request) =>
    request.url().includes('animatedTabIndicator'),
  );
  await page.getByRole('tab', { name: 'Rankings' }).click();

  expect((await indicatorRequest).url()).toContain('animatedTabIndicator');
});

test('shows the District Points tab while its data loads', async ({ page }) => {
  await delayRequests(page, /\/district_points/, 3000);
  await gotoHydrated(page, '/event/2026necmp1');

  await expect(page.getByRole('tab', { name: 'District Points' })).toBeVisible({
    timeout: 1000,
  });
});

test.describe('/event/2026necmp Media tab', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/event/2026necmp');
    await page.getByRole('tab', { name: 'Media' }).click();
  });

  test('shows the media count in the tab', async ({ page }) => {
    await expect(page.getByRole('tab', { name: /^Media \d+$/ })).toBeVisible();
  });

  test('links to the event media suggestion form', async ({ page }) => {
    await expect(
      page.getByRole('link', { name: 'Add Event Media' }),
    ).toHaveAttribute('href', '/suggest/event/media?event_key=2026necmp');
  });

  test('shows the photo galleries heading', async ({ page }) => {
    await expect(
      page.getByRole('heading', { name: 'Photo Galleries' }),
    ).toBeVisible();
  });

  test('shows the SmugMug album gallery', async ({ page }) => {
    await expect(page.getByTestId('smugmug-album-gallery')).toBeVisible();
  });

  test('links to the NE FIRST SmugMug gallery', async ({ page }) => {
    await expect(
      page
        .getByTestId('smugmug-album-gallery')
        .locator('a[href*="nefirst.smugmug.com"]')
        .first(),
    ).toBeVisible();
  });
});

test.describe('/event/2019cmptx', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/event/2019cmptx');
  });

  test('shows the Round Robin Semifinals standings', async ({ page }) => {
    await expect(
      page.getByRole('heading', { name: 'Round Robin Semifinals' }),
    ).toBeVisible();
  });

  ['Champ Points', 'Advance to Finals'].forEach((name) => {
    test(`shows the ${name} column in the round robin standings`, async ({
      page,
    }) => {
      await expect(page.getByRole('columnheader', { name })).toBeVisible();
    });
  });

  test('shows the Turing win-loss-tie record', async ({ page }) => {
    await expect(page.getByRole('row', { name: /^1 Turing/ })).toContainText(
      '5-0-0',
    );
  });

  test('shows the Turing championship points', async ({ page }) => {
    await expect(page.getByRole('row', { name: /^1 Turing/ })).toContainText(
      '10',
    );
  });
});

test.describe('/event/2007cmp table of contents', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/event/2007cmp');
    await page
      .getByRole('button', { name: 'Playoff Matches', exact: true })
      .click();
  });

  ['Alliances', 'Playoff Bracket'].forEach((name) => {
    test(`leaves ${name} out of the table of contents when the event has none mobile`, async ({
      page,
    }) => {
      await expect(page.getByRole('link', { name, exact: true })).toHaveCount(
        0,
      );
    });
  });
});

test('shows no table of contents for an event without results mobile', async ({
  page,
}) => {
  await gotoHydrated(page, '/event/2020casj');

  await expect(page.locator('[data-toc-bar]')).toHaveCount(0);
});

test('lists the playoff bracket in the table of contents mobile', async ({
  page,
  mockTba,
}) => {
  await stubMilMatches(mockTba);
  await stubMilAlliances(mockTba);
  await gotoHydrated(page, '/event/2024mil');
  await page
    .getByRole('button', { name: 'Qualification Matches', exact: true })
    .click();

  await expect(
    page.getByRole('link', { name: 'Playoff Bracket', exact: true }),
  ).toBeVisible();
});

test('hides round robin standings for a non-round-robin event', async ({
  page,
}) => {
  await gotoHydrated(page, '/event/2023cmptx');

  await expect(
    page.getByRole('heading', { name: 'Round Robin Semifinals' }),
  ).toHaveCount(0);
});

test('shows finished qualification matches before elims are posted mobile', async ({
  page,
}) => {
  await gotoHydrated(page, '/event/2018nhmm');

  await expect(
    page.getByRole('link', { name: 'Quals 1', exact: true }),
  ).toBeVisible();
});

test.describe('/event/2015rismi', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/event/2015rismi');
  });

  test('shows playoff advancement below the playoff matches', async ({
    page,
  }) => {
    await expect(
      page
        .locator('#playoff-matches')
        .getByRole('heading', { name: 'Playoff Advancement' }),
    ).toBeVisible();
  });

  test('shows the quarterfinal advancement standings', async ({ page }) => {
    await expect(
      page.getByRole('heading', { name: 'Quarterfinals' }),
    ).toBeVisible();
  });

  test('shows the semifinal advancement standings', async ({ page }) => {
    await expect(
      page.getByRole('heading', { name: 'Semifinals' }),
    ).toBeVisible();
  });
});

test('hides average-score advancement for a non-2015-format event', async ({
  page,
  mockTba,
}) => {
  await stubMilMatches(mockTba);
  await stubMilAlliances(mockTba);
  await gotoHydrated(page, '/event/2024mil');

  await expect(
    page.getByRole('heading', { name: 'Playoff Advancement' }),
  ).toHaveCount(0);
});

test('shows practice matches on the Practice tab', async ({ page }) => {
  await gotoHydrated(page, '/event/2026nysu');

  await page.getByRole('tab', { name: 'Practice' }).click();

  await expect(
    page.getByRole('link', { name: 'Practice 5', exact: true }),
  ).toBeVisible();
});

test('skips the practice matches request for an offseason event', async ({
  page,
}) => {
  const practiceRequests = recordRequests(page, '/matches/practice');

  await gotoHydrated(page, '/event/2024cc');

  expect(practiceRequests).toEqual([]);
});

test('hides the practice tab for an offseason event', async ({ page }) => {
  await gotoHydrated(page, '/event/2024cc');

  await expect(page.getByRole('tab', { name: 'Practice' })).toHaveCount(0);
});

test('shows the favorite button for an event', async ({ page }) => {
  await page.goto('/event/2024casj');

  await expect(
    page.getByRole('button', { name: /add to favorites/i }),
  ).toBeVisible();
});

async function openQuixilverDialog(page: Page) {
  await page.getByRole('searchbox', { name: 'Search teams' }).fill('Quixilver');
  await page.getByRole('button', { name: '604 - Quixilver' }).click();
}

test.describe('event teams directory', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await stubMilMatches(mockTba);
    await mockTba(
      getEventTeams,
      { path: { event_key: '2024mil' } },
      mil2024Teams,
    );
    await mockTba(
      getEventTeamMedia,
      { path: { event_key: '2024mil' } },
      mil2024TeamMedia,
    );
    await gotoHydrated(page, '/event/2024mil');
    await page.getByRole('tab', { name: /^Teams/ }).click();
    await page.getByRole('searchbox', { name: 'Search teams' }).waitFor();
  });

  ['', ' mobile'].forEach((viewport) => {
    test(`filters teams by name${viewport}`, async ({ page }) => {
      await page
        .getByRole('searchbox', { name: 'Search teams' })
        .fill('Quixilver');

      await expect(
        page.getByRole('region', { name: 'Event teams' }).getByRole('listitem'),
      ).toHaveCount(1);
    });

    test(`opens the team dialog from row whitespace${viewport}`, async ({
      page,
    }) => {
      await page
        .getByRole('searchbox', { name: 'Search teams' })
        .fill('Quixilver');
      const row = page
        .getByRole('region', { name: 'Event teams' })
        .getByRole('listitem');
      const bounds = await row.boundingBox();
      if (!bounds) throw new Error('Team row is not visible');
      await row.click({
        position: { x: bounds.width / 2, y: bounds.height - 2 },
      });

      await expect(
        page.getByRole('dialog', { name: 'Team 604 — Quixilver' }),
      ).toBeVisible();
    });

    test(`shows the team's matches in the dialog${viewport}`, async ({
      page,
    }) => {
      await openQuixilverDialog(page);

      await expect(
        page
          .getByRole('dialog')
          .getByRole('link', { name: /^Quals \d+$/ })
          .first(),
      ).toBeVisible();
    });

    test(`keeps location clicks separate from team navigation${viewport}`, async ({
      page,
    }) => {
      await page
        .getByRole('searchbox', { name: 'Search teams' })
        .fill('Quixilver');
      const popupPromise = page.waitForEvent('popup');
      await page
        .getByRole('region', { name: 'Event teams' })
        .getByRole('link', { name: 'San Jose, CA, USA' })
        .click();
      const popup = await popupPromise;
      await popup.waitForLoadState('domcontentloaded');

      expect(new URL(page.url()).pathname).toBe('/event/2024mil');
      expect(popup.url()).toMatch(/google\.com\/maps|maps\.google\.com/);
    });

    test(`restores teams when search is cleared${viewport}`, async ({
      page,
    }) => {
      await page
        .getByRole('searchbox', { name: 'Search teams' })
        .fill('Quixilver');
      await page.getByRole('button', { name: 'Clear search' }).click();

      await expect(
        page.getByRole('region', { name: 'Event teams' }).getByRole('listitem'),
      ).toHaveCount(75);
    });
  });

  test('keeps the video link clear of the break label in the team dialog mobile', async ({
    page,
  }) => {
    await openQuixilverDialog(page);
    const dialog = page.getByRole('dialog');
    const label = await dialog
      .getByText('Qualifications', { exact: true })
      .boundingBox();
    const link = await dialog
      .getByRole('link', { name: 'Watch All Videos' })
      .boundingBox();
    if (!label || !link) throw new Error('Break row is not visible');

    expect(label.x + label.width).toBeLessThanOrEqual(link.x);
  });
});

test.describe('/event/2026miliv pit map', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/event/2026miliv#teams');
  });

  test('requests team colors when the pit map opens', async ({ page }) => {
    const colorsRequest = page.waitForRequest((request) =>
      request.url().includes('api.frc-colors.com'),
    );

    await page.getByRole('button', { name: 'Pit map' }).click();

    expect((await colorsRequest).url()).toContain('/v1/event/2026miliv');
  });

  ['', ' mobile'].forEach((viewport) => {
    test(`shows the pit map from the Teams tab${viewport}`, async ({
      page,
    }) => {
      await page.getByRole('button', { name: 'Pit map' }).click();

      await expect(page.getByRole('group', { name: 'Pit map' })).toBeVisible();
    });
  });

  test('links a pit team number to the team page', async ({ page }) => {
    await page.getByRole('button', { name: 'Pit map' }).click();

    await expect(
      page
        .getByRole('group', { name: 'Pit map' })
        .getByRole('link', { name: '3414', exact: true }),
    ).toHaveAttribute('href', '/team/3414/2026');
  });
});

test('labels the pit map with teams from the sibling division', async ({
  page,
}) => {
  await gotoHydrated(page, '/event/2026necmp1#teams');

  await page.getByRole('button', { name: 'Pit map' }).click();

  await expect(
    page
      .getByRole('group', { name: 'Pit map' })
      .getByRole('link', { name: '1071', exact: true }),
  ).toBeVisible();
});

test('shows historical teams without avatars', async ({ page }) => {
  await gotoHydrated(page, '/event/2017casj');
  await page.getByRole('tab', { name: /^Teams/ }).click();
  await page.getByRole('searchbox', { name: 'Search teams' }).fill('254');

  await expect(
    page.getByRole('button', { name: '254 - The Cheesy Poofs' }),
  ).toBeVisible();
  await expect(
    page
      .getByRole('region', { name: 'Event teams' })
      .getByRole('img', { name: 'Team Avatar' }),
  ).toHaveCount(0);
});

test.describe('/event/2024mil tabs and the URL hash', () => {
  test.beforeEach(async ({ mockTba }) => {
    await stubMilMatches(mockTba);
    await stubMilRankings(mockTba);
    await stubMilCoprs(mockTba);
    await mockTba(
      getEventAwards,
      { path: { event_key: '2024mil' } },
      mil2024Awards,
    );
  });

  test('clicking a tab puts it in the hash without a new history entry', async ({
    page,
  }) => {
    await gotoHydrated(page, '/event/2024mil');
    await page.getByRole('tab', { name: 'Rankings' }).click();
    await expect(page).toHaveURL(/#rankings$/);
    await page.getByRole('tab', { name: 'Awards' }).click();
    await expect(page).toHaveURL(/#awards$/);
    await page.goBack();
    // Replaced, not pushed: back leaves the event page entirely
    await expect(page).not.toHaveURL(/\/event\/2024mil/);
  });

  test('opens the tab named by the hash on load', async ({ page }) => {
    await gotoHydrated(page, '/event/2024mil#media');
    await expect(page.getByRole('tab', { name: 'Media' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
  });

  test("understands the old site's hash names", async ({ page }) => {
    await gotoHydrated(page, '/event/2024mil#event-insights');
    await expect(page.getByRole('tab', { name: 'Insights' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
  });

  test('ignores a hash that is not a tab', async ({ page }) => {
    await gotoHydrated(page, '/event/2024mil#not-a-tab');
    await expect(page.getByRole('tab', { name: 'Results' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
  });
});

test.describe('/event/2025camb Champs Qual Points tab', () => {
  test('links to the full regional pool rankings', async ({ page }) => {
    await gotoHydrated(page, '/event/2025camb');
    await page.getByRole('tab', { name: 'Champs Qual Points' }).click();

    await expect(
      page.getByRole('link', { name: 'Full regional pool rankings' }),
    ).toHaveAttribute('href', '/events/regional/2025');
  });
});

test.describe('/event/2016casd', () => {
  test('labels the event with its 2016 week', async ({ page }) => {
    await gotoHydrated(page, '/event/2016casd');

    await expect(page.getByText('Week 1', { exact: true })).toBeVisible();
  });
});

test.describe('/event/2023micmp playoff matches', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/event/2023micmp');
  });

  [['Round 1'], ['Round 3']].forEach(([round]) => {
    test(`labels ${round} of the 4-team double elimination`, async ({
      page,
    }) => {
      await expect(
        page.locator('#playoff-matches').getByText(round, { exact: true }),
      ).toBeVisible();
    });
  });
});

test.describe('/event/2024mil hash', () => {
  test('opens the default tab when the hash has a stray percent sign', async ({
    page,
    mockTba,
  }) => {
    await stubMilMatches(mockTba);
    await gotoHydrated(page, '/event/2024mil#100%');

    await expect(page.getByRole('tab', { name: 'Results' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
  });
});
