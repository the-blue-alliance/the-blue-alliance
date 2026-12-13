import {
  getDistrictHistory,
  getDistrictInsights,
  getDistrictsByYear,
  getEvent,
  getEventsByYear,
  getInsightsNotablesYear,
  getInsightsV2Year,
  getMatch,
  getRegionalRankings,
  getSearchIndex,
  getStatus,
  getTeam,
  getTeamEvents,
  getTeamHistory,
  getTeamsSimple,
} from '~/api/tba/read';
import type { FileRouteTypes } from '~/routeTree.gen';

import { type MockTba, expect, test } from './fixtures';
import fimHistory from './mocks/data/district/fim/history.json' with { type: 'json' };
import fimInsights from './mocks/data/district/fim/insights.json' with { type: 'json' };
import districts2024 from './mocks/data/districts/2024.json' with { type: 'json' };
import mil2024 from './mocks/data/event/2024mil.json' with { type: 'json' };
import events2024 from './mocks/data/events/2024.json' with { type: 'json' };
import insightsAllTime from './mocks/data/insights/0.json' with { type: 'json' };
import insights2024 from './mocks/data/insights/2024.json' with { type: 'json' };
import notables from './mocks/data/insights/notables/0.json' with { type: 'json' };
import match2024milF1m2 from './mocks/data/match/2024mil_f1m2.json' with { type: 'json' };
import status from './mocks/data/status.json' with { type: 'json' };
import frc254 from './mocks/data/team/frc254.json' with { type: 'json' };
import frc604 from './mocks/data/team/frc604.json' with { type: 'json' };
import frc604Events from './mocks/data/team/frc604/events.json' with { type: 'json' };
import frc604History from './mocks/data/team/frc604/history.json' with { type: 'json' };
import teams0 from './mocks/data/teams/0/simple.json' with { type: 'json' };
import teams1 from './mocks/data/teams/1/simple.json' with { type: 'json' };

type RoutePath = FileRouteTypes['fullPaths'];

// Keep the runtime route list in sync with TanStack Router's generated route
// types. A newly added or removed route must be reflected here before its
// smoke test can be generated.
function defineAllRoutes<T extends readonly RoutePath[]>(
  routes: T &
    ([RoutePath] extends [T[number]] ? unknown : 'Missing routes') &
    ([T[number]] extends [RoutePath] ? unknown : 'Extra routes'),
): T {
  return routes;
}

const allRoutes = defineAllRoutes([
  '/',
  '/$shortKey',
  '/about',
  '/account/',
  '/account/mytba',
  '/add-data',
  '/apidocs',
  '/apidocs/v3',
  '/apidocs/webhooks',
  '/bigquery',
  '/brand',
  '/contact',
  '/district/$districtAbbreviation/{-$year}',
  '/district/$districtAbbreviation/insights',
  '/districts/{-$year}',
  '/donate',
  '/event/$eventKey',
  '/event/$eventKey/feed',
  '/events/$districtAbbreviation/$year',
  '/events/regional/{-$year}',
  '/events/{-$year}',
  '/faq',
  '/gameday',
  '/gameday/$eventCode',
  '/hall-of-fame',
  '/insights/{-$year}',
  '/local/debug',
  '/match_suggestion',
  '/match/$matchKey',
  '/privacy',
  '/request/apiwrite',
  '/search',
  '/suggest/event/media',
  '/suggest/event/video',
  '/suggest/match/video',
  '/suggest/review/',
  '/suggest/review/$suggestionType',
  '/suggest/team/media',
  '/suggest/team/social_media',
  '/swag',
  '/team/$teamNumber/{-$year}',
  '/team/$teamNumber/history',
  '/team/$teamNumber/stats',
  '/teams/{-$pgNum}',
  '/thanks',
  '/webcasts',
] as const);

type RouteParameterToken<Segment extends string> =
  Segment extends `{-$${infer Parameter}}`
    ? `{-$${Parameter}}`
    : Segment extends `$${infer Parameter}`
      ? `$${Parameter}`
      : never;

type RouteParameters<Path extends string> =
  Path extends `${infer Segment}/${infer Rest}`
    ? RouteParameterToken<Segment> | RouteParameters<Rest>
    : RouteParameterToken<Path>;

type RouteParameter = RouteParameters<(typeof allRoutes)[number]>;

const parameterValues = {
  $eventKey: ['2024mil'],
  $eventCode: ['2024mil'],
  '{-$year}': ['', '2024'],
  $matchKey: ['2024mil_f1m2'],
  $year: ['2024'],
  '{-$pgNum}': ['', '1'],
  $districtAbbreviation: ['fim'],
  $teamNumber: ['604'],
  $suggestionType: ['match'],
  $shortKey: ['254'],
} satisfies Record<RouteParameter, readonly string[]>;

const externalRedirectRoutes: readonly RoutePath[] = ['/bigquery', '/swag'];
const nonPageRoutes: readonly RoutePath[] = ['/event/$eventKey/feed'];

type Stub = (mockTba: MockTba) => Promise<void>;

interface RouteTestCase {
  path: string;
  stub: Stub;
}

const stubStatus: Stub = async (mockTba) => {
  await mockTba(getStatus, {}, status);
};

const stubFimHistory: Stub = async (mockTba) => {
  await mockTba(
    getDistrictHistory,
    { path: { district_abbreviation: 'fim' } },
    fimHistory,
  );
};

const stubEvents2027: Stub = async (mockTba) => {
  await mockTba(getEventsByYear, { path: { year: 2027 } }, []);
};

const stubFrc604: Stub = async (mockTba) => {
  await mockTba(getTeam, { path: { team_key: 'frc604' } }, frc604);
};

const stubTeamsPage: Stub = async (mockTba) => {
  await mockTba(getTeamsSimple, { path: { page_num: 0 } }, teams0);
  await mockTba(getTeamsSimple, { path: { page_num: 1 } }, teams1);
};

const routeStubs: Record<string, Stub> = {
  '/': async (mockTba) => {
    await stubEvents2027(mockTba);
    // The server also loads the events of its own clock's year
    await mockTba(
      getEventsByYear,
      { path: { year: new Date().getFullYear() } },
      [],
    );
  },
  '/254': async (mockTba) => {
    await mockTba(getTeam, { path: { team_key: 'frc254' } }, frc254);
  },
  '/district/fim/': stubFimHistory,
  '/district/fim/2024': stubFimHistory,
  '/district/fim/insights': async (mockTba) => {
    await stubFimHistory(mockTba);
    await mockTba(
      getDistrictInsights,
      { path: { district_abbreviation: 'fim' } },
      fimInsights,
    );
  },
  '/districts/': async (mockTba) => {
    await mockTba(getDistrictsByYear, { path: { year: 2027 } }, []);
  },
  '/districts/2024': async (mockTba) => {
    await mockTba(getDistrictsByYear, { path: { year: 2024 } }, districts2024);
  },
  '/event/2024mil': async (mockTba) => {
    await mockTba(getEvent, { path: { event_key: '2024mil' } }, mil2024);
  },
  '/events/fim/2024': stubFimHistory,
  '/events/regional/': async (mockTba) => {
    await mockTba(getRegionalRankings, { path: { year: 2026 } }, []);
  },
  '/events/': async (mockTba) => {
    await stubEvents2027(mockTba);
    await mockTba(getDistrictsByYear, { path: { year: 2027 } }, []);
  },
  '/events/2024': async (mockTba) => {
    await mockTba(getEventsByYear, { path: { year: 2024 } }, events2024);
    await mockTba(getDistrictsByYear, { path: { year: 2024 } }, districts2024);
  },
  '/hall-of-fame': async (mockTba) => {
    await mockTba(getInsightsNotablesYear, { path: { year: 0 } }, notables);
  },
  '/insights/': async (mockTba) => {
    await mockTba(getInsightsV2Year, { path: { year: 0 } }, insightsAllTime);
  },
  '/insights/2024': async (mockTba) => {
    await mockTba(getInsightsV2Year, { path: { year: 2024 } }, insights2024);
    await mockTba(getEventsByYear, { path: { year: 2024 } }, events2024);
  },
  '/match/2024mil_f1m2': async (mockTba) => {
    await mockTba(getEvent, { path: { event_key: '2024mil' } }, mil2024);
    await mockTba(
      getMatch,
      { path: { match_key: '2024mil_f1m2' } },
      match2024milF1m2,
    );
  },
  '/match_suggestion': stubEvents2027,
  '/search': async (mockTba) => {
    await mockTba(getSearchIndex, {}, { teams: [], events: [] });
  },
  '/team/604/': stubFrc604,
  '/team/604/2024': stubFrc604,
  '/team/604/history': async (mockTba) => {
    await stubFrc604(mockTba);
    await mockTba(
      getTeamHistory,
      { path: { team_key: 'frc604' } },
      frc604History,
    );
  },
  '/team/604/stats': async (mockTba) => {
    await stubFrc604(mockTba);
    await mockTba(
      getTeamEvents,
      { path: { team_key: 'frc604' } },
      frc604Events,
    );
  },
  '/teams/': stubTeamsPage,
  '/teams/1': stubTeamsPage,
  '/webcasts': stubEvents2027,
};

function cartesianProduct<T>(arrays: readonly (readonly T[])[]): T[][] {
  return arrays.reduce<T[][]>(
    (products, values) =>
      products.flatMap((product) => values.map((value) => [...product, value])),
    [[]],
  );
}

function getRouteParameters(route: RoutePath): RouteParameter[] {
  return (route.match(/(\$\w+|\{-\$\w+\})/g) ?? []) as RouteParameter[];
}

function generateRouteTestCases(): RouteTestCase[] {
  return allRoutes
    .filter(
      (route) =>
        !externalRedirectRoutes.includes(route) &&
        !nonPageRoutes.includes(route),
    )
    .flatMap((route) => {
      const parameters = getRouteParameters(route);
      const combinations = cartesianProduct(
        parameters.map((parameter) => parameterValues[parameter]),
      );

      return combinations.map((combination) => {
        const path = parameters.reduce<string>(
          (path, parameter, index) =>
            path.replace(parameter, combination[index] ?? ''),
          route,
        );
        return { path, stub: routeStubs[path] ?? stubStatus };
      });
    });
}

const routeTestCases = generateRouteTestCases();

test.describe('Route smoke tests', () => {
  for (const { path, stub } of routeTestCases) {
    test(`${path} reaches hydrated state without runtime errors`, async ({
      page,
      mockTba,
    }) => {
      await stub(mockTba);
      const pageErrors: Error[] = [];
      page.on('pageerror', (error) => pageErrors.push(error));

      await page.goto(path);
      await expect(page.locator('body[data-hydrated]')).toBeVisible();

      expect(pageErrors).toHaveLength(0);
    });
  }
});
