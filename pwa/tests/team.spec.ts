import type { Page } from '@playwright/test';

import {
  getEventAlliances,
  getTeam,
  getTeamAwardsByYear,
  getTeamEventsByYear,
  getTeamEventsStatusesByYear,
  getTeamMatchesByYear,
  getTeamSocialMedia,
} from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated, hangRequests } from './helpers';
import casj2024Alliances from './mocks/data/event/2024casj/alliances.json' with { type: 'json' };
import frc604 from './mocks/data/team/frc604.json' with { type: 'json' };
import frc604Awards2024 from './mocks/data/team/frc604/awards/2024.json' with { type: 'json' };
import frc604Events2024 from './mocks/data/team/frc604/events/2024.json' with { type: 'json' };
import frc604EventStatuses2024 from './mocks/data/team/frc604/events/2024/statuses.json' with { type: 'json' };
import frc604Matches2024 from './mocks/data/team/frc604/matches/2024.json' with { type: 'json' };
import frc604SocialMedia from './mocks/data/team/frc604/social_media.json' with { type: 'json' };

test('shows the team name while event alliances are still loading', async ({
  page,
  mockTba,
}) => {
  await mockTba(
    getTeam,
    { path: { team_key: 'frc604' } },
    {
      key: 'frc604',
      team_number: 604,
      nickname: 'Mocked Quixilver',
      name: 'Leland High School',
      school_name: 'Leland High School',
      city: 'San Jose',
      state_prov: 'California',
      country: 'USA',
      address: null,
      postal_code: '95120',
      gmaps_place_id: null,
      gmaps_url: null,
      lat: null,
      lng: null,
      location_name: null,
      website: 'https://frc604.org',
      rookie_year: 2001,
      motto: null,
    },
  );
  await mockTba(
    getTeamEventsByYear,
    { path: { team_key: 'frc604', year: 2024 } },
    frc604Events2024,
  );
  await hangRequests(page, /\/api\/v3\/event\/[^/]+\/alliances/);

  await page.goto('/team/604/2024');

  await expect(page.locator('h1')).toHaveText('Team 604 - Mocked Quixilver');
});

test('shows a social media placeholder while team social media is loading', async ({
  page,
}) => {
  await hangRequests(page, /\/api\/v3\/team\/frc604\/social_media/);

  await page.goto('/team/604/2024');

  await expect(
    page.getByRole('status', { name: 'Loading social media' }),
  ).toBeVisible();
});

[
  ['history', '/team/604/history', 'History'],
  ['stats', '/team/604/stats', 'Stats'],
  ['specific year', '/team/604/2024', '2024'],
].forEach(([pageName, path, currentYearLabel]) => {
  test(`keeps the year selector the same size on the ${pageName} page`, async ({
    page,
  }) => {
    await gotoHydrated(page, path);

    const boundingBox = await page
      .getByRole('button', { name: currentYearLabel, exact: true })
      .boundingBox();

    expect({ width: boundingBox?.width, height: boundingBox?.height }).toEqual({
      width: 180,
      height: 40,
    });
  });
});

test.describe('/team/1768/2026', () => {
  test('links Onshape models from the media gallery', async ({ page }) => {
    await gotoHydrated(page, '/team/1768/2026');

    await expect(
      page
        .getByTestId('team-media-gallery')
        .getByRole('link', { name: 'Nightshade 2026' }),
    ).toHaveAttribute('href', /^https:\/\/cad\.onshape\.com\/documents\//);
  });
});

test.describe('/team/604/2015', () => {
  test('shows the team avatar from a recent year', async ({ page }) => {
    await gotoHydrated(page, '/team/604/2015');

    await expect(
      page.getByRole('img', { name: 'Team Avatar', exact: true }),
    ).toBeVisible();
  });
});

test.describe('/team/604/2024', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(getTeam, { path: { team_key: 'frc604' } }, frc604);
    await mockTba(
      getTeamEventsByYear,
      { path: { team_key: 'frc604', year: 2024 } },
      frc604Events2024,
    );
    await mockTba(
      getTeamMatchesByYear,
      { path: { team_key: 'frc604', year: 2024 } },
      frc604Matches2024,
    );
    await mockTba(
      getTeamAwardsByYear,
      { path: { team_key: 'frc604', year: 2024 } },
      frc604Awards2024,
    );
    await mockTba(
      getTeamSocialMedia,
      { path: { team_key: 'frc604' } },
      frc604SocialMedia,
    );
    await mockTba(
      getTeamEventsStatusesByYear,
      { path: { team_key: 'frc604', year: 2024 } },
      frc604EventStatuses2024,
    );
    await mockTba(
      getEventAlliances,
      { path: { event_key: '2024casj' } },
      casj2024Alliances,
    );
    await gotoHydrated(page, '/team/604/2024');
  });

  test('displays the team name', async ({ page }) => {
    await expect(page.locator('h1')).toHaveText('Team 604 - Quixilver');
  });

  test('links the team location', async ({ page }) => {
    await expect(
      page.getByRole('link', { name: 'San Jose, CA, USA' }),
    ).toBeVisible();
  });

  test('shows the team sponsor summary', async ({ page }) => {
    await expect(
      // Live data: the sponsor count changes as the team updates its sponsors.
      page.getByRole('button', {
        name: /^Leland High School with \d+ sponsors$/,
      }),
    ).toBeVisible();
  });

  test('shows the team rookie year', async ({ page }) => {
    await expect(page.getByText('Rookie Year: 2001')).toBeVisible();
  });

  test('links to the social media suggestion form', async ({ page }) => {
    await expect(
      page.getByRole('link', { name: 'Add Social Media' }),
    ).toHaveAttribute('href', '/suggest/team/social_media?team_key=frc604');
  });

  [
    ['FRC Events', 'https://frc-events.firstinspires.org/team/604'],
    ['Statbotics', 'https://www.statbotics.io/team/604'],
    ['Match13', 'https://www.match13.com/team/604'],
  ].forEach(([name, href]) => {
    test(`links to the ${name} team page`, async ({ page }) => {
      await expect(page.getByRole('link', { name })).toHaveAttribute(
        'href',
        href,
      );
    });
  });

  [
    ['Facebook', 'https://www.facebook.com/frc604'],
    ['GitHub', 'https://github.com/frc604'],
    ['Instagram', 'https://www.instagram.com/frc604'],
    ['X', 'https://x.com/frc604'],
  ].forEach(([name, href], index) => {
    test(`links to the ${name} profile`, async ({ page }) => {
      await expect(
        page.getByRole('link', { name: 'frc604', exact: true }).nth(index),
      ).toHaveAttribute('href', href);
    });
  });

  test('links to the YouTube channel', async ({ page }) => {
    await expect(page.getByRole('link', { name: '@frc604' })).toHaveAttribute(
      'href',
      'https://www.youtube.com/@frc604',
    );
  });

  [
    ['team information', 'team-info'],
    ['Silicon Valley Regional', '2024casj'],
    ['Sacramento Regional', '2024cada'],
    ['Monterey Bay Regional', '2024camb'],
    ['Milstein Division', '2024mil'],
    ['Einstein Field', '2024cmptx'],
    ['Sunset Showdown', '2024sunshow'],
    ['Chezy Champs', '2024cc'],
  ].forEach(([name, slug]) => {
    test(`provides a table-of-contents link for ${name}`, async ({ page }) => {
      await expect(page.locator(`a[href$="#${slug}"]`)).toBeVisible();
    });
  });

  test('mobile: names the scrolled-to event in the table-of-contents bar', async ({
    page,
  }) => {
    await page
      .locator('section[id="2024camb"]')
      .evaluate((section) => section.scrollIntoView({ block: 'start' }));

    await expect(
      page
        .locator('[data-toc-bar]')
        .getByRole('button', { name: 'Monterey Bay', exact: true }),
    ).toBeVisible();
  });

  [
    ['Silicon Valley Regional', '2024casj', '/event/2024casj'],
    ['Sacramento Regional', '2024cada', '/event/2024cada'],
    ['Monterey Bay Regional', '2024camb', '/event/2024camb'],
    ['Milstein Division', '2024mil', '/event/2024mil'],
    ['Einstein Field', '2024cmptx', '/event/2024cmptx'],
    ['Sunset Showdown', '2024sunshow', '/event/2024sunshow'],
    ['Chezy Champs', '2024cc', '/event/2024cc'],
  ].forEach(([name, sectionId, href]) => {
    test(`links the ${name} event section to its event page`, async ({
      page,
    }) => {
      await expect(
        page.locator(`section[id="${sectionId}"]`).getByRole('link', { name }),
      ).toHaveAttribute('href', href);
    });
  });

  [
    [
      'Silicon Valley Regional',
      '2024casj',
      /Quality Award.*Regional Finalists/,
    ],
    [
      'Sacramento Regional',
      '2024cada',
      /Regional Winners.*Industrial Design Award sponsored by General Motors/,
    ],
    [
      'Monterey Bay Regional',
      '2024camb',
      /Regional Winners.*Innovation in Control Award.*Woodie Flowers Finalist Award/,
    ],
    [
      'Milstein Division',
      '2024mil',
      /Championship Division Winner.*Autonomous Award/,
    ],
    ['Sunset Showdown', '2024sunshow', /Finalist/],
  ].forEach(([name, sectionId, awards]) => {
    test(`shows ${name} awards in its event section`, async ({ page }) => {
      await expect(page.locator(`section[id="${sectionId}"]`)).toContainText(
        awards,
      );
    });
  });

  test('shows a watch-all-videos link for event matches', async ({ page }) => {
    await expect(
      page.getByRole('link', { name: 'Watch All Videos' }).first(),
    ).toBeVisible();
  });

  test('highlights the current team in its alliance', async ({ page }) => {
    await expect(
      page
        .locator('section[id="2024casj"]')
        .locator('a[aria-current="page"]')
        .filter({ hasText: /^604$/ })
        .locator('div'),
    ).toHaveClass(/bg-primary/);
  });

  test('does not mark an alliance partner as the current page', async ({
    page,
  }) => {
    await expect(
      page
        .locator('section[id="2024casj"]')
        .getByRole('heading', { name: 'Alliance 3' })
        .locator('..')
        .getByRole('link', { name: '3256', exact: true }),
    ).not.toHaveAttribute('aria-current');
  });

  test('watch-all-videos links point to YouTube playlists', async ({
    page,
  }) => {
    await expect(
      page.getByRole('link', { name: 'Watch All Videos' }).first(),
    ).toHaveAttribute(
      'href',
      /^https:\/\/www\.youtube\.com\/watch_videos\?video_ids=[\w,-]+&title=.+$/,
    );
  });

  test('watch-all-videos links open in a new tab', async ({ page }) => {
    await expect(
      page.getByRole('link', { name: 'Watch All Videos' }).first(),
    ).toHaveAttribute('target', '_blank');
  });

  test('shows the season record summary', async ({ page }) => {
    await expect(page.locator('body')).toContainText(
      'Team 604 was 58-10-1 in official play and 78-21-1 overall in 2024.',
    );
  });

  test('does not show a district rank for a non-district team', async ({
    page,
  }) => {
    await expect(page.locator('body')).not.toContainText(', they ranked #');
  });

  test('mobile: displays the team name', async ({ page }) => {
    await expect(page.locator('h1')).toHaveText('Team 604 - Quixilver');
  });

  test('mobile: displays the team location', async ({ page }) => {
    await expect(
      page.getByRole('link', { name: 'San Jose, CA, USA' }),
    ).toBeVisible();
  });

  test('mobile: displays the rookie year', async ({ page }) => {
    await expect(page.getByText('Rookie Year: 2001')).toBeVisible();
  });

  test('mobile: displays the season record summary', async ({ page }) => {
    await expect(page.locator('body')).toContainText(
      'Team 604 was 58-10-1 in official play and 78-21-1 overall in 2024.',
    );
  });

  test('shows the favorite button', async ({ page }) => {
    await expect(
      page.getByRole('button', { name: /add to favorites/i }),
    ).toBeVisible();
  });

  test('opens the login dialog when the favorite button is clicked', async ({
    page,
  }) => {
    await page.getByRole('button', { name: /add to favorites/i }).click();

    await expect(page.getByText('Sign in to use myTBA')).toBeVisible();
  });
});

test.describe('/team/2713/2024', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/team/2713/2024');
  });

  test('displays the district ranking summary', async ({ page }) => {
    await expect(page.locator('body')).toContainText(
      /In the New England district, they ranked #\d+ with \d+ points\./,
    );
  });

  test('links the district ranking to the New England district page', async ({
    page,
  }) => {
    await expect(
      page.getByRole('link', { name: 'New England district' }),
    ).toHaveAttribute('href', '/district/ne/2024');
  });
});

test.describe('/team/4946/2026', () => {
  test.beforeEach(async ({ page }) => {
    await page.setViewportSize({ width: 1600, height: 900 });
    await gotoHydrated(page, '/team/4946/2026');
  });

  test('keeps blue banners from adjacent event appearances separated', async ({
    page,
  }) => {
    const bannersAreSeparated = await page
      .locator('section:not(#team-info) [data-testid="award-banner"]')
      .evaluateAll(
        ([firstBanner, secondBanner]) =>
          firstBanner.getBoundingClientRect().bottom <=
          secondBanner.getBoundingClientRect().top,
      );

    expect(bannersAreSeparated).toBe(true);
  });
});

test.describe('/team/3467/2026', () => {
  const mayhemSection = (page: Page) => page.locator('section[id="2026nhmm"]');

  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/team/3467/2026');
  });

  test('offers a tab for the remapped B robot', async ({ page }) => {
    await expect(
      mayhemSection(page).getByRole('tab', { name: '3467B' }),
    ).toBeVisible();
  });

  test('leaves B robot matches off the main robot tab', async ({ page }) => {
    await expect(
      mayhemSection(page)
        .getByRole('tabpanel')
        .getByRole('link', { name: 'Quals 1', exact: true }),
    ).toHaveCount(0);
  });

  test('lists B robot matches on its tab', async ({ page }) => {
    await mayhemSection(page).getByRole('tab', { name: '3467B' }).click();

    await expect(
      mayhemSection(page)
        .getByRole('tabpanel')
        .getByRole('link', { name: 'Quals 1', exact: true }),
    ).toBeVisible();
  });
});

test.describe('/team/11175/2026', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/team/11175/2026');
  });

  test('strikes through and underlines the team in a match it was disqualified from', async ({
    page,
  }) => {
    await expect(
      page
        .locator('section[id="2026ctsou"]')
        .getByRole('link', { name: '11175', exact: true })
        .first(),
    ).toHaveCSS('text-decoration-line', 'underline line-through');
  });
});

test.describe('/team/6324/history', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/team/6324/history');
  });

  test('alternates highlights between years', async ({ page }) => {
    const highlightsAlternate = await page
      .locator('tbody td[rowspan]')
      .evaluateAll((yearCells) => {
        const backgrounds = yearCells
          .slice(0, 4)
          .map((cell) => getComputedStyle(cell).backgroundColor);

        return (
          backgrounds.length === 4 &&
          backgrounds[0] !== backgrounds[1] &&
          backgrounds[0] === backgrounds[2] &&
          backgrounds[1] === backgrounds[3]
        );
      });

    expect(highlightsAlternate).toBe(true);
  });

  test('separates adjacent years', async ({ page }) => {
    const yearDividersAreVisible = await page
      .locator('tbody td[rowspan]')
      .locator('..')
      .evaluateAll((yearRows) =>
        yearRows
          .slice(1)
          .every((row) => getComputedStyle(row).borderTopWidth !== '0px'),
      );

    expect(yearDividersAreVisible).toBe(true);
  });
});

function isImgurThumb(url: string): boolean {
  return /i\.imgur\.com\/[A-Za-z0-9]{7}[mlh]\.\w+(\?.*)?$/.test(url);
}

function isImgurOriginal(url: string): boolean {
  return (
    /i\.imgur\.com\/[A-Za-z0-9]+\.\w+(\?.*)?$/.test(url) && !isImgurThumb(url)
  );
}

test.describe('/team/254/2026', () => {
  test.beforeEach(async ({ page }) => {
    await gotoHydrated(page, '/team/254/2026');
  });

  test('renders multiple robot picture slides', async ({ page }) => {
    await expect(
      page
        .locator('[aria-roledescription="carousel"]')
        .first()
        .locator('[aria-roledescription="slide"]')
        .nth(3),
    ).toBeVisible();
  });

  [
    ['first', 'eager', 'auto'],
    ['next', 'lazy', 'low'],
  ].forEach(([position, loading, fetchPriority], index) => {
    test(`loads the ${position} robot picture with the expected priority`, async ({
      page,
    }) => {
      const image = page
        .locator('[aria-roledescription="carousel"]')
        .first()
        .locator('img')
        .nth(index);
      await expect(image).toHaveAttribute('loading', loading);
      await expect(image).toHaveAttribute('fetchpriority', fetchPriority);
    });

    test(`mobile: loads the ${position} robot picture with the expected loading strategy`, async ({
      page,
    }) => {
      await expect(
        page
          .locator('[aria-roledescription="carousel"]')
          .first()
          .locator('img')
          .nth(index),
      ).toHaveAttribute('loading', loading);
    });
  });

  test('uses a resized Imgur URL for the first robot picture', async ({
    page,
  }) => {
    const firstImage = page
      .locator('[aria-roledescription="carousel"]')
      .first()
      .locator('img')
      .first();
    const firstSrc = await firstImage.evaluate(
      (element) => (element as HTMLImageElement).currentSrc,
    );

    expect(isImgurThumb(firstSrc)).toBe(true);
  });

  test('does not render an image for the last deferred slide', async ({
    page,
  }) => {
    const lastSlide = page
      .locator('[aria-roledescription="carousel"]')
      .first()
      .locator('[aria-roledescription="slide"]')
      .last();

    await expect(lastSlide.locator('img')).toHaveCount(0);
  });

  test('links the first robot picture to a larger image', async ({ page }) => {
    await expect(
      page
        .locator('[aria-roledescription="carousel"]')
        .first()
        .locator('a[target="_blank"]')
        .first(),
    ).toHaveAttribute('href', /^https?:\/\//);
  });

  test('advances to the next robot picture when next is clicked', async ({
    page,
  }) => {
    const firstSlide = page
      .locator('[aria-roledescription="carousel"]')
      .first()
      .locator('[aria-roledescription="slide"]')
      .first();
    const initialX = await firstSlide.evaluate(
      (element) => element.getBoundingClientRect().x,
    );

    await page.getByRole('button', { name: 'Next slide' }).click();

    await expect
      .poll(() =>
        firstSlide.evaluate((element) => element.getBoundingClientRect().x),
      )
      .toBeLessThan(initialX - 100);
  });

  test('returns to the first robot picture when previous is clicked', async ({
    page,
  }) => {
    const firstSlide = page
      .locator('[aria-roledescription="carousel"]')
      .first()
      .locator('[aria-roledescription="slide"]')
      .first();
    const initialX = await firstSlide.evaluate(
      (element) => element.getBoundingClientRect().x,
    );
    await page.getByRole('button', { name: 'Next slide' }).click();

    await page.getByRole('button', { name: 'Previous slide' }).click();

    await expect
      .poll(() =>
        firstSlide.evaluate((element) => element.getBoundingClientRect().x),
      )
      .toBeGreaterThan(initialX - 100);
  });

  test('starts the robot pictures at the first slide after changing years', async ({
    page,
  }) => {
    await page.getByRole('button', { name: 'Next slide' }).click();
    await page.getByRole('button', { name: 'Next slide' }).click();
    await page.getByRole('button', { name: '2026' }).click();
    await page.getByRole('menuitem', { name: '2025' }).click();
    await page.waitForURL('/team/254/2025');

    await expect(
      page.getByRole('button', { name: 'Go to slide 1', exact: true }),
    ).toHaveAttribute('aria-current', 'true');
  });

  test('displays media gallery links', async ({ page }) => {
    await expect(
      page
        .getByTestId('team-media-gallery')
        .locator('a[target="_blank"]')
        .first(),
    ).toHaveAttribute('href', /^https?:\/\//);
  });

  test('requests resized Imgur images for the media gallery', async ({
    page,
  }) => {
    const imgurRequestUrls = () =>
      page.evaluate(() =>
        performance
          .getEntriesByType('resource')
          .map((entry) => entry.name)
          .filter((url) => url.includes('i.imgur.com')),
      );
    await page.getByTestId('team-media-gallery').scrollIntoViewIfNeeded();
    await expect
      .poll(async () => (await imgurRequestUrls()).length)
      .toBeGreaterThan(3);

    expect(
      (await imgurRequestUrls()).every((url) => !isImgurOriginal(url)),
    ).toBe(true);
  });

  test('waits to request media gallery images until the gallery nears the viewport', async ({
    page,
  }) => {
    await page.waitForLoadState('networkidle');

    const galleryImageRequested = await page
      .getByTestId('team-media-gallery')
      .locator('img')
      .last()
      .evaluate(
        (img: HTMLImageElement) =>
          performance.getEntriesByName(img.currentSrc || img.src).length > 0,
      );

    expect(galleryImageRequested).toBe(false);
  });
});

test.describe('/team/604/2025', () => {
  test('links the regional pool ranking to the regional rankings page', async ({
    page,
  }) => {
    await gotoHydrated(page, '/team/604/2025');

    await expect(
      page.getByRole('link', { name: 'regional pool', exact: true }),
    ).toHaveAttribute('href', '/events/regional/2025');
  });
});

[
  ['shows', '/team/254/2024', 1],
  ['hides', '/team/1002/2017', 0],
].forEach(([verb, path, count]) => {
  test(`${verb} the blue banners section on ${path}`, async ({ page }) => {
    await gotoHydrated(page, String(path));

    await expect(page.getByTestId('blue-banners')).toHaveCount(Number(count));
  });
});
