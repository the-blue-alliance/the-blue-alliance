import {
  useQueries,
  useQuery,
  useQueryClient,
  useSuspenseQuery,
} from '@tanstack/react-query';
import { Link, createFileRoute, notFound } from '@tanstack/react-router';
import { type ComponentProps, Suspense, lazy, useMemo, useState } from 'react';

import ParentEventIcon from '~icons/lucide/arrow-up-right';
import SourceIcon from '~icons/lucide/badge-check';
import TeamsIcon from '~icons/lucide/bot';
import DateIcon from '~icons/lucide/calendar-days';
import MediaIcon from '~icons/lucide/camera';
import StatbotIcon from '~icons/lucide/chart-spline';
import ScoutingIcon from '~icons/lucide/clipboard-list';
import Match13Icon from '~icons/lucide/cloud';
import GlobeIcon from '~icons/lucide/globe';
import RankingsIcon from '~icons/lucide/list-ordered';
import DistrictPointsIcon from '~icons/lucide/map';
import LocationIcon from '~icons/lucide/map-pin';
import AgendaIcon from '~icons/lucide/paperclip';
import PracticeIcon from '~icons/lucide/repeat';
import InsightsIcon from '~icons/lucide/scatter-chart';
import ChampsQualPointsIcon from '~icons/lucide/star';
import AwardsIcon from '~icons/lucide/trophy';
import LiveWebcastIcon from '~icons/lucide/video';
import ResultsIcon from '~icons/mdi/tournament';

import { getEventColorsOptions } from '~/api/colors/@tanstack/react-query.gen';
import {
  Award,
  CompLevel,
  EliminationAlliance,
  Event,
  EventDistrictPoints,
  EventType,
  Match,
  Media,
  PlayoffType,
  RegionalAdvancement,
  Team,
  Webcast,
} from '~/api/tba/read';
import {
  getEventAlliancesOptions,
  getEventAwardsOptions,
  getEventCoprsOptions,
  getEventDistrictPointsOptions,
  getEventMatchesOptions,
  getEventMediaOptions,
  getEventNexusInfoOptions,
  getEventOprsOptions,
  getEventOptions,
  getEventPlayoffAdvancementOptions,
  getEventPracticeMatchesOptions,
  getEventRankingsOptions,
  getEventSimpleOptions,
  getEventTeamMediaOptions,
  getEventTeamsOptions,
  getEventTeamsStatusesOptions,
  getInsightsV2YearCategoryOptions,
  getRegionalAdvancementOptions,
  getRegionalChampsPoolPointsOptions,
} from '~/api/tba/read/@tanstack/react-query.gen';
import AddToCalendarLinks from '~/components/tba/addToCalendarLinks';
import AllianceSelectionTable from '~/components/tba/allianceSelectionTable';
import AwardRecipientLink from '~/components/tba/awardRecipientLink';
import { ComponentOprsTable } from '~/components/tba/componentOprsTable';
import { DataTable, type TbaColumnDef } from '~/components/tba/dataTable';
import DetailEntity from '~/components/tba/detailEntity';
import DoubleElim4TeamBracket from '~/components/tba/doubleElim4TeamBracket';
import EliminationBracket from '~/components/tba/eliminationBracket';
import EventPracticeTab from '~/components/tba/eventPracticeTab';
import { EventSuccessRateTable } from '~/components/tba/eventSuccessRateTable';
import EventTeamsTab from '~/components/tba/eventTeamsTab';
import FavoriteButton from '~/components/tba/favoriteButton';
import InlineIcon from '~/components/tba/inlineIcon';
import {
  DistrictLink,
  EventLink,
  EventLocationLink,
  TeamLink,
} from '~/components/tba/links';
import LoadingSkeleton from '~/components/tba/loadingSkeleton';
import {
  CHANGE_IN_COMP_LEVEL_BREAKER,
  CHANGE_IN_DOUBLE_ELIM_ROUND_BREAKER,
  END_OF_DAY_BREAKER,
  START_OF_ELIMS_BREAKER,
  START_OF_QUALS_BREAKER,
} from '~/components/tba/match/breakers';
import SimpleMatchRowsWithBreaks from '~/components/tba/match/matchRows';
import QualMatchesCollapse from '~/components/tba/match/qualMatchesCollapse';
import PlayoffAdvancement2015Table from '~/components/tba/playoffAdvancement2015Table';
import RankingsTable from '~/components/tba/rankingsTable';
import RoundRobinRankingsTable from '~/components/tba/roundRobinRankingsTable';
import ScoutingTab from '~/components/tba/scoutingTab';
import SmugmugAlbumGallery from '~/components/tba/smugmugAlbumGallery';
import { WebcastIcon } from '~/components/tba/socialBadges';
import {
  TableOfContents,
  TableOfContentsSection,
} from '~/components/tba/tableOfContents';
import { TeamLinkWithTooltip } from '~/components/tba/teamTooltip';
import TraditionalBracket from '~/components/tba/traditionalBracket';
import { YoutubeEmbed } from '~/components/tba/videoEmbeds';
import {
  AnimatedTabs,
  AnimatedTabsTrigger,
} from '~/components/ui/animated-tabs';
import { Badge } from '~/components/ui/badge';
import { Button, buttonVariants } from '~/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '~/components/ui/dropdown-menu';
import { TabsContent, TabsList } from '~/components/ui/tabs';
import { DISTRICT_EVENT_TYPES, SEASON_EVENT_TYPES } from '~/lib/api/EventType';
import {
  ROUND_ROBIN_TYPES,
  TRADITIONAL_BRACKET_TYPES,
} from '~/lib/api/PlayoffType';
import { sortAwardsComparator } from '~/lib/awardUtils';
import {
  eventCacheControlHeaders,
  getCurrentWeekEvents,
  getEventDateString,
  getEventWeekString,
  getPublicAgendaUrl,
  hasEventEnded,
  isAfterEventEndDate,
  isEventWithinADay,
  isValidEventKey,
  stripParentPrefix,
} from '~/lib/eventUtils';
import { getFinalsResult, sortMatchComparator } from '~/lib/matchUtils';
import { getEventVideos, getSmugmugAlbums } from '~/lib/mediaUtils';
import { type NexusMatchStatus, buildNexusStatusMap } from '~/lib/nexus';
import {
  eventOprsToComponents,
  getDefaultCoprYAxisComponentName,
  getDefaultTeleopComponentName,
} from '~/lib/oprUtils';
import { staleTimeForYear } from '~/lib/queryClient';
import { sortTeamKeysComparator } from '~/lib/teamUtils';
import { useHashTab } from '~/lib/useHashTab';
import { MODEL_TYPE, doThrowNotFound } from '~/lib/utils';

// Lazy-loaded: recharts is heavy and this chart only renders once the
// insights tab is opened, which most visitors never do.
type CoprScatterChartComponent =
  typeof import('~/components/tba/charts/coprScatterChart').default;

let preloadedCoprScatterChart: CoprScatterChartComponent | undefined;

const loadCoprScatterChart = () =>
  import('~/components/tba/charts/coprScatterChart').then((module) => {
    preloadedCoprScatterChart = module.default;
    return module;
  });

const LazyCoprScatterChart = lazy(loadCoprScatterChart);

function CoprScatterChart(props: ComponentProps<CoprScatterChartComponent>) {
  const [Chart] = useState(
    () => preloadedCoprScatterChart ?? LazyCoprScatterChart,
  );
  return <Chart {...props} />;
}

export const Route = createFileRoute('/event/$eventKey')({
  staticData: {
    // Drawn in the server-rendered TOC placeholder. Matches aren't in the
    // loader data, so this assumes the event has qualification matches.
    tocPreview: () => ({ activeLabel: 'Qualification Matches' }),
  },
  loader: async ({ params, context: { queryClient } }) => {
    if (!isValidEventKey(params.eventKey)) {
      throw notFound();
    }

    // Event keys are prefixed with their 4-digit year (e.g. "2024mil"), so we
    // can determine the staleTime tier without waiting on the event fetch.
    const eventYear = Number(params.eventKey.slice(0, 4));
    const eventStaleTime = staleTimeForYear(eventYear);

    // spawn these now, we don't need to await them yet though
    const matchesQuery = queryClient
      .ensureQueryData({
        ...getEventMatchesOptions({ path: { event_key: params.eventKey } }),
        staleTime: eventStaleTime,
      })
      .catch(() => []);
    const alliancesQuery = queryClient
      .ensureQueryData({
        ...getEventAlliancesOptions({ path: { event_key: params.eventKey } }),
        staleTime: eventStaleTime,
      })
      .catch(() => []);
    // App Engine buffers SSR responses, so anything fetched on the server
    // delays the first byte. Non-blocking data loads in the browser only.
    if (!import.meta.env.SSR) {
      void queryClient.prefetchQuery({
        ...getEventTeamsOptions({ path: { event_key: params.eventKey } }),
        staleTime: eventStaleTime,
      });
    }

    const event = await queryClient
      .ensureQueryData({
        ...getEventOptions({ path: { event_key: params.eventKey } }),
        staleTime: eventStaleTime,
      })
      .catch(doThrowNotFound);

    await Promise.all([matchesQuery, alliancesQuery]);

    // event needs to be returned so we can access it in meta
    return { eventKey: params.eventKey, event };
  },
  headers: ({ loaderData }) => eventCacheControlHeaders(loaderData?.event),
  head: ({ loaderData }) => {
    if (!loaderData) {
      return {
        meta: [
          { title: 'Event Not Found - The Blue Alliance' },
          {
            name: 'description',
            content:
              'Videos and match results for the FIRST Robotics Competition.',
          },
        ],
      };
    }

    const event = loaderData.event;
    const jsonLd = {
      '@context': 'https://schema.org',
      '@type': 'SportsEvent',
      name: `${event.name} ${event.year}`,
      description: `${event.year} ${event.name} FIRST Robotics Competition`,
      startDate: event.start_date,
      endDate: event.end_date,
      url: `https://www.thebluealliance.com/event/${event.key}`,
      ...(event.lat &&
        event.lng && {
          location: {
            '@type': 'Place',
            name: event.location_name ?? event.name,
            address: {
              '@type': 'PostalAddress',
              addressLocality: event.city,
              addressRegion: event.state_prov,
              addressCountry: event.country,
            },
            geo: {
              '@type': 'GeoCoordinates',
              latitude: event.lat,
              longitude: event.lng,
            },
          },
        }),
      organizer: {
        '@type': 'Organization',
        name: 'FIRST',
        url: 'https://www.firstinspires.org',
      },
    };

    return {
      meta: [
        {
          title: `${event.name} (${event.year}) - The Blue Alliance`,
        },
        {
          name: 'description',
          content: `Videos and match results for the ${event.year} ${event.name} FIRST Robotics Competition.`,
        },
      ],
      scripts: [
        {
          type: 'application/ld+json',
          children: JSON.stringify(jsonLd),
        },
      ],
    };
  },
  component: EventPage,
}); // v8 ignore start -- TanStack Router's dev-only HMR code maps to this line
// v8 ignore stop

const EVENT_TAB_VALUES = [
  'results',
  'rankings',
  'awards',
  'teams',
  'insights',
  'district-points',
  'champs-qual-points',
  'media',
  'scouting',
  'practice',
] as const;
const EVENT_TAB_LABELS: Record<(typeof EVENT_TAB_VALUES)[number], string> = {
  results: 'Results',
  rankings: 'Rankings',
  awards: 'Awards',
  teams: 'Teams',
  insights: 'Insights',
  'district-points': 'District Points',
  'champs-qual-points': 'Champs Qual Points',
  media: 'Media',
  scouting: 'Scouting',
  practice: 'Practice',
};
// Hash names the Jinja event page has used for years, so old links still work
const LEGACY_EVENT_TAB_HASHES = {
  'event-insights': 'insights',
  'cmp-points': 'champs-qual-points',
} as const;

function EventPage() {
  const { eventKey } = Route.useLoaderData();

  // Event keys are prefixed with their 4-digit year (e.g. "2024mil").
  const eventStaleTime = staleTimeForYear(Number(eventKey.slice(0, 4)));

  const { data: event } = useSuspenseQuery({
    ...getEventOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
  });

  const matchesQuery = useQuery({
    ...getEventMatchesOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
  });
  const matches = useMemo(() => matchesQuery.data ?? [], [matchesQuery.data]);
  const tabs = useHashTab({
    values: EVENT_TAB_VALUES,
    defaultValue: matches.length > 0 ? 'results' : 'teams',
    legacyHashes: LEGACY_EVENT_TAB_HASHES,
  });
  const [intendedTabs, setIntendedTabs] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const tabIsWanted = (...values: string[]) =>
    values.some((v) => v === tabs.value || intendedTabs.has(v));
  const intendTab = (value: string) =>
    setIntendedTabs((prev) =>
      prev.has(value) ? prev : new Set([...prev, value]),
    );

  const canHavePracticeMatches =
    SEASON_EVENT_TYPES.has(event.event_type) && event.year >= 2015;
  const practiceMatchesQuery = useQuery({
    ...getEventPracticeMatchesOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
    enabled: canHavePracticeMatches,
  });
  const practiceMatches = practiceMatchesQuery.data ?? [];
  const shouldShowPracticeTab =
    canHavePracticeMatches &&
    (practiceMatchesQuery.isPending || practiceMatches.length > 0);

  const alliancesQuery = useQuery({
    ...getEventAlliancesOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
  });
  const alliances = alliancesQuery.data ?? [];

  const awardsQuery = useQuery({
    ...getEventAwardsOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
  });

  const usesLegacyOprs = event.year <= 2014;

  const oprsQuery = useQuery({
    ...getEventOprsOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
    enabled: usesLegacyOprs,
  });

  const wantsCoprs = !usesLegacyOprs && tabIsWanted('insights', 'scouting');

  const coprsQuery = useQuery({
    ...getEventCoprsOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
    enabled: wantsCoprs,
  });

  const colorsQuery = useQuery({
    ...getEventColorsOptions({ path: { eventKey: eventKey } }),
    staleTime: eventStaleTime,
    enabled: wantsCoprs,
  });

  const rankingsQuery = useQuery({
    ...getEventRankingsOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
  });

  const teamsQuery = useQuery({
    ...getEventTeamsOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
  });

  const teamMediaQuery = useQuery({
    ...getEventTeamMediaOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
    enabled: tabIsWanted('teams', 'scouting'),
  });

  const eventMediaQuery = useQuery({
    ...getEventMediaOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
  });

  const teamStatusesQuery = useQuery({
    ...getEventTeamsStatusesOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
    enabled: tabIsWanted('teams'),
  });

  const isDistrictEvent = DISTRICT_EVENT_TYPES.has(event.event_type);
  const districtPointsQuery = useQuery({
    ...getEventDistrictPointsOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
    enabled: isDistrictEvent,
  });

  const regionalChampsPoolPointsQuery = useQuery({
    ...getRegionalChampsPoolPointsOptions({ path: { event_key: eventKey } }),
    staleTime: eventStaleTime,
    enabled: event.event_type === EventType.REGIONAL,
  });

  const regionalAdvancementQuery = useQuery({
    ...getRegionalAdvancementOptions({ path: { year: event.year } }),
    staleTime: eventStaleTime,
    enabled: event.event_type === EventType.REGIONAL,
  });

  // For division events: fetch the parent event (to get its name and division_keys)
  const parentEventQuery = useQuery({
    ...getEventOptions({
      path: { event_key: event.parent_event_key ?? '' },
    }),
    staleTime: eventStaleTime,
    enabled: event.parent_event_key !== null,
  });

  // Sibling division keys = parent's division_keys minus this event
  const siblingDivisionKeys = useMemo(
    () =>
      (parentEventQuery.data?.division_keys ?? []).filter(
        (k) => k !== eventKey,
      ),
    [parentEventQuery.data, eventKey],
  );

  const siblingDivisionQueries = useQueries({
    queries: siblingDivisionKeys.map((key) => ({
      ...getEventSimpleOptions({ path: { event_key: key } }),
      staleTime: eventStaleTime,
    })),
  });

  const siblingEvents = siblingDivisionQueries
    .map((q) => q.data)
    .filter((e): e is NonNullable<typeof e> => e !== undefined);

  // For parent events: fetch each division event
  const ownDivisionQueries = useQueries({
    queries: event.division_keys.map((key) => ({
      ...getEventSimpleOptions({ path: { event_key: key } }),
      staleTime: eventStaleTime,
    })),
  });

  const ownDivisionEvents = ownDivisionQueries
    .map((q) => q.data)
    .filter((e): e is NonNullable<typeof e> => e !== undefined);

  const { data: nexusInfo } = useQuery({
    ...getEventNexusInfoOptions({ path: { event_key: eventKey } }),
    staleTime: 30_000,
  });
  const nexusStatusByKey = useMemo(
    () => buildNexusStatusMap(nexusInfo),
    [nexusInfo],
  );
  const sortedMatches = useMemo(
    () => matches.toSorted(sortMatchComparator),
    [matches],
  );

  const isCmpFinals = event.event_type === EventType.CMP_FINALS;
  const shouldPreviewAwardsTab =
    SEASON_EVENT_TYPES.has(event.event_type) && hasEventEnded(event);
  const shouldPreviewInsightsTab = matches.length > 0;
  const queryClient = useQueryClient();
  const intendInsights = () => {
    intendTab('insights');
    void queryClient.prefetchQuery({
      ...getInsightsV2YearCategoryOptions({
        path: { year: event.year, category: 'game_stats' },
      }),
      staleTime: staleTimeForYear(event.year),
    });
    void loadCoprScatterChart();
  };
  const isInsightsPending = usesLegacyOprs
    ? oprsQuery.isPending
    : coprsQuery.isPending || colorsQuery.isPending;
  const hasInsightsData = usesLegacyOprs
    ? !!oprsQuery.data
    : !!(coprsQuery.data && colorsQuery.data);
  const shouldPreviewRankingsTab = matches.length > 0 && !isCmpFinals;
  const shouldPreviewDistrictPointsTab = isDistrictEvent && matches.length > 0;

  return (
    <div>
      <div className="mb-2 flex items-center gap-2">
        <h1 className="text-3xl font-medium">
          {event.name} {event.year}
        </h1>
        <FavoriteButton modelKey={eventKey} modelType={MODEL_TYPE.EVENT} />
      </div>
      {event.parent_event_key && (
        <div className="mb-2">
          <DropdownMenu>
            <DropdownMenuTrigger
              render={
                <Button variant="outline" className="cursor-pointer py-1.5" />
              }
            >
              Other Divisions
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              {siblingEvents.map((e) => (
                <DropdownMenuItem
                  key={e.key}
                  className="cursor-pointer"
                  render={
                    <Link
                      to="/event/$eventKey"
                      params={{ eventKey: e.key }}
                      className="text-foreground"
                    />
                  }
                >
                  {stripParentPrefix(e.name, parentEventQuery.data?.name)}
                </DropdownMenuItem>
              ))}
              {(parentEventQuery.isPending ||
                siblingDivisionQueries.some((q) => q.isPending)) && (
                <LoadingSkeleton
                  label="Loading divisions"
                  className="m-1 h-6 w-40"
                />
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      )}
      {event.division_keys.length > 0 && (
        <div className="mb-2">
          <DropdownMenu>
            <DropdownMenuTrigger
              render={
                <Button variant="outline" className="cursor-pointer py-1.5" />
              }
            >
              Event Divisions
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              {ownDivisionEvents.map((e) => (
                <DropdownMenuItem
                  key={e.key}
                  className="cursor-pointer"
                  render={
                    <Link
                      to="/event/$eventKey"
                      params={{ eventKey: e.key }}
                      className="text-foreground"
                    />
                  }
                >
                  {stripParentPrefix(e.name, event.name)}
                </DropdownMenuItem>
              ))}
              {ownDivisionQueries.some((q) => q.isPending) && (
                <LoadingSkeleton
                  label="Loading divisions"
                  className="m-1 h-6 w-40"
                />
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      )}

      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <div className="space-y-1">
          {event.district && (
            <DetailEntity icon={<GlobeIcon />}>
              <DistrictLink
                districtAbbreviation={event.district.abbreviation}
                year={event.district.year}
              >
                {event.district.display_name}
              </DistrictLink>{' '}
              Event
            </DetailEntity>
          )}
          {event.parent_event_key && (
            <DetailEntity icon={<ParentEventIcon />}>
              Winners advance to{' '}
              <EventLink eventOrKey={event.parent_event_key}>
                {parentEventQuery.isPending ? (
                  <LoadingSkeleton
                    label="Loading parent event"
                    className="inline-block h-4 w-40 align-middle"
                  />
                ) : (
                  (parentEventQuery.data?.name ?? event.parent_event_key)
                )}
              </EventLink>
            </DetailEntity>
          )}
          <DetailEntity icon={<DateIcon />}>
            {getEventDateString(event, 'long')}
            <AddToCalendarLinks event={event} />
            {getEventWeekString(event) && (
              <Badge className="mx-2 h-[1.5em] align-text-top">
                {getEventWeekString(event)}
              </Badge>
            )}
          </DetailEntity>
          <DetailEntity icon={<LocationIcon />}>
            <EventLocationLink event={event} />
          </DetailEntity>
          {event.website && (
            <DetailEntity icon={<GlobeIcon />}>
              <a href={event.website} target="_blank" rel="noreferrer">
                View event&apos;s website
              </a>
            </DetailEntity>
          )}
          {event.first_event_code && (
            <DetailEntity icon={<SourceIcon />}>
              Details on{' '}
              <a
                href={`https://frc-events.firstinspires.org/${event.year}/${event.first_event_code}`}
                target="_blank"
                rel="noreferrer"
              >
                FRC Events
              </a>
            </DetailEntity>
          )}
          {(!hasEventEnded(event) || isEventWithinADay(event)) &&
            getPublicAgendaUrl(event) && (
              <DetailEntity icon={<AgendaIcon />}>
                <a
                  href={getPublicAgendaUrl(event) ?? ''}
                  target="_blank"
                  rel="noreferrer"
                >
                  Public Agenda
                </a>
              </DetailEntity>
            )}
          <div className="flex items-center gap-4">
            <DetailEntity icon={<StatbotIcon />}>
              <a
                href={`https://www.statbotics.io/event/${event.key}`}
                target="_blank"
                rel="noreferrer"
              >
                Statbotics
              </a>
            </DetailEntity>
            <DetailEntity icon={<Match13Icon />}>
              <a
                href={`https://www.match13.com/event/${event.key}`}
                target="_blank"
                rel="noreferrer"
              >
                Match13
              </a>
            </DetailEntity>
          </div>
          {event.webcasts.length > 0 &&
            getCurrentWeekEvents([event]).length > 0 && (
              <DetailEntity className="font-medium" icon={<LiveWebcastIcon />}>
                Watch live on <a href={`/gameday/${eventKey}`}>TBA GameDay</a>
              </DetailEntity>
            )}
        </div>
        <Link
          to="/suggest/event/video"
          search={{ event_key: eventKey }}
          className={buttonVariants({ variant: 'secondary' })}
        >
          Add Match Videos
        </Link>
      </div>

      <AnimatedTabs
        value={tabs.value}
        onValueChange={tabs.onValueChange}
        className="mt-4"
      >
        <TabsList
          className="grid h-auto grid-cols-2 items-center max-lg:*:min-w-0
            max-lg:*:px-2 max-lg:*:whitespace-normal lg:flex lg:flex-wrap
            lg:justify-evenly lg:*:basis-1
            [&>:last-child:nth-child(odd)]:col-span-2"
        >
          {(matches.length > 0 || alliances.length > 0) && (
            <AnimatedTabsTrigger value="results">
              <InlineIcon>
                <ResultsIcon />
                {EVENT_TAB_LABELS.results}
              </InlineIcon>
            </AnimatedTabsTrigger>
          )}
          {!isCmpFinals &&
            (shouldPreviewRankingsTab ||
              (rankingsQuery.data &&
                rankingsQuery.data.rankings.length > 0)) && (
              <AnimatedTabsTrigger value="rankings">
                <InlineIcon>
                  <RankingsIcon />
                  {EVENT_TAB_LABELS.rankings}
                </InlineIcon>
              </AnimatedTabsTrigger>
            )}
          {((shouldPreviewAwardsTab && awardsQuery.isPending) ||
            (awardsQuery.data !== undefined &&
              awardsQuery.data.length > 0)) && (
            <AnimatedTabsTrigger value="awards">
              <InlineIcon>
                <AwardsIcon />
                {EVENT_TAB_LABELS.awards}
              </InlineIcon>
            </AnimatedTabsTrigger>
          )}
          <AnimatedTabsTrigger
            value="teams"
            onPointerEnter={() => intendTab('teams')}
            onFocus={() => intendTab('teams')}
          >
            <InlineIcon>
              <TeamsIcon />
              {EVENT_TAB_LABELS.teams}
              <Badge className="mx-2 h-[1.5em] align-text-top" variant="inline">
                {teamsQuery.isPending ? (
                  <LoadingSkeleton
                    label="Loading team count"
                    className="h-3 w-4"
                  />
                ) : (
                  (teamsQuery.data?.length ?? '-')
                )}
              </Badge>
            </InlineIcon>
          </AnimatedTabsTrigger>
          {((shouldPreviewInsightsTab && isInsightsPending) ||
            hasInsightsData) &&
            matches.length > 0 && (
              <AnimatedTabsTrigger
                value="insights"
                onPointerEnter={intendInsights}
                onFocus={intendInsights}
              >
                <InlineIcon>
                  <InsightsIcon />
                  {EVENT_TAB_LABELS.insights}
                </InlineIcon>
              </AnimatedTabsTrigger>
            )}
          {isDistrictEvent &&
            ((shouldPreviewDistrictPointsTab &&
              districtPointsQuery.isPending) ||
              districtPointsQuery.data) && (
              <AnimatedTabsTrigger value="district-points">
                <InlineIcon>
                  <DistrictPointsIcon />
                  {EVENT_TAB_LABELS['district-points']}
                </InlineIcon>
              </AnimatedTabsTrigger>
            )}
          {event.event_type === EventType.REGIONAL &&
            (event.year >= 2025 || regionalAdvancementQuery.data != null) && (
              <AnimatedTabsTrigger value="champs-qual-points">
                <InlineIcon>
                  <ChampsQualPointsIcon />
                  {EVENT_TAB_LABELS['champs-qual-points']}
                </InlineIcon>
              </AnimatedTabsTrigger>
            )}
          <AnimatedTabsTrigger value="media">
            <InlineIcon>
              <MediaIcon />
              {EVENT_TAB_LABELS.media}
              <Badge className="mx-2 h-[1.5em] align-text-top" variant="inline">
                {eventMediaQuery.isPending ? (
                  <LoadingSkeleton
                    label="Loading media count"
                    className="h-3 w-4"
                  />
                ) : eventMediaQuery.data ? (
                  eventMediaQuery.data.length + event.webcasts.length
                ) : (
                  '-'
                )}
              </Badge>
            </InlineIcon>
          </AnimatedTabsTrigger>
          <AnimatedTabsTrigger
            value="scouting"
            onPointerEnter={() => intendTab('scouting')}
            onFocus={() => intendTab('scouting')}
          >
            <InlineIcon>
              <ScoutingIcon />
              {EVENT_TAB_LABELS.scouting}
            </InlineIcon>
          </AnimatedTabsTrigger>
          {shouldShowPracticeTab && (
            <AnimatedTabsTrigger value="practice">
              <InlineIcon>
                <PracticeIcon />
                {EVENT_TAB_LABELS.practice}
              </InlineIcon>
            </AnimatedTabsTrigger>
          )}
        </TabsList>

        <TabsContent value="results" keepMounted className="data-hidden:hidden">
          <ResultsTab
            event={event}
            sortedMatches={sortedMatches}
            alliances={alliances}
            nexusStatusByKey={nexusStatusByKey}
            otherTabLabel={
              tabs.value === 'results'
                ? undefined
                : EVENT_TAB_LABELS[tabs.value]
            }
          />
        </TabsContent>

        {!isCmpFinals && (
          <TabsContent value="rankings">
            {rankingsQuery.isPending ? (
              <TabSkeleton label="Loading rankings" />
            ) : (
              rankingsQuery.data && (
                <RankingsTable
                  year={event.year}
                  rankings={rankingsQuery.data}
                  winners={
                    getFinalsResult(
                      alliances,
                      matches,
                      isAfterEventEndDate(event),
                    ).winner?.picks ?? []
                  }
                  captains={alliances.map((a) => a.picks[0])}
                />
              )
            )}
          </TabsContent>
        )}

        <TabsContent value="awards">
          {awardsQuery.isPending ? (
            <TabSkeleton label="Loading awards" />
          ) : (
            awardsQuery.data && <AwardsTab awards={awardsQuery.data} />
          )}
        </TabsContent>

        <TabsContent value="teams">
          {(teamsQuery.isPending || teamMediaQuery.isPending) && (
            <TabSkeleton label="Loading teams" />
          )}
          {teamsQuery.data && teamMediaQuery.data && (
            <EventTeamsTab
              event={event}
              teams={teamsQuery.data}
              matches={sortedMatches}
              media={teamMediaQuery.data}
              statuses={teamStatusesQuery.data}
              pitMap={nexusInfo?.pit_map}
              nexusEventKey={nexusInfo?.nexus_event_key}
              relatedEventKeys={[
                ...siblingDivisionKeys,
                ...event.division_keys,
              ]}
            />
          )}
        </TabsContent>

        <TabsContent value="insights">
          <div className="space-y-6">
            {isInsightsPending && <TabSkeleton label="Loading insights" />}
            {oprsQuery.data && (
              <ComponentOprsTable
                title="OPRs"
                coprs={eventOprsToComponents(oprsQuery.data)}
                year={event.year}
              />
            )}
            {coprsQuery.data && Object.keys(coprsQuery.data).length > 0 && (
              <>
                <Suspense
                  fallback={
                    <div
                      className="h-96 w-full animate-pulse rounded-lg
                        bg-muted/50"
                    />
                  }
                >
                  <CoprScatterChart
                    colors={colorsQuery.data ?? { teams: {} }}
                    coprs={coprsQuery.data}
                    defaultXCopr={getDefaultTeleopComponentName(event.year)}
                    defaultYCopr={getDefaultCoprYAxisComponentName(
                      coprsQuery.data,
                      event.year,
                    )}
                  />
                </Suspense>
                <ComponentOprsTable
                  title="Component OPRs"
                  coprs={coprsQuery.data}
                  year={event.year}
                />
              </>
            )}
            <EventSuccessRateTable eventKey={eventKey} year={event.year} />
          </div>
        </TabsContent>

        {isDistrictEvent && (
          <TabsContent value="district-points">
            {districtPointsQuery.isPending && (
              <TabSkeleton label="Loading district points" />
            )}
            {districtPointsQuery.data && (
              <DistrictPointsTab
                districtPoints={districtPointsQuery.data}
                year={event.year}
              />
            )}
          </TabsContent>
        )}

        {event.event_type === EventType.REGIONAL &&
          (event.year >= 2025 || regionalAdvancementQuery.data != null) && (
            <TabsContent value="champs-qual-points">
              {teamsQuery.isPending ||
              regionalChampsPoolPointsQuery.isPending ||
              regionalAdvancementQuery.isPending ? (
                <TabSkeleton label="Loading champs qual points" />
              ) : (
                <ChampsQualPointsTab
                  teams={teamsQuery.data ?? []}
                  champsPoolPoints={regionalChampsPoolPointsQuery.data ?? null}
                  advancement={regionalAdvancementQuery.data ?? null}
                  eventKey={eventKey}
                  eventWeek={event.week}
                  year={event.year}
                />
              )}
            </TabsContent>
          )}

        <TabsContent value="media">
          <MediaTab
            webcasts={event.webcasts}
            media={eventMediaQuery.data ?? []}
            eventKey={event.key}
          />
          {eventMediaQuery.isPending && <TabSkeleton label="Loading media" />}
        </TabsContent>

        <TabsContent value="scouting">
          {(teamsQuery.isPending || teamMediaQuery.isPending) && (
            <TabSkeleton label="Loading scouting" />
          )}
          {teamsQuery.data && teamMediaQuery.data && (
            <ScoutingTab
              teams={teamsQuery.data}
              media={teamMediaQuery.data}
              matches={sortedMatches}
              eventKey={event.key}
              coprs={coprsQuery.data ?? undefined}
            />
          )}
        </TabsContent>

        <TabsContent value="practice">
          {canHavePracticeMatches && practiceMatchesQuery.isPending && (
            <TabSkeleton label="Loading practice matches" />
          )}
          {practiceMatches.length > 0 && (
            <EventPracticeTab event={event} matches={practiceMatches} />
          )}
        </TabsContent>
      </AnimatedTabs>
    </div>
  );
}

function ResultsTab({
  event,
  sortedMatches,
  alliances,
  nexusStatusByKey,
  otherTabLabel,
}: {
  event: Event;
  sortedMatches: Match[];
  alliances: EliminationAlliance[];
  nexusStatusByKey?: Record<string, NexusMatchStatus>;
  /** Label of the open tab when it isn't this one (this tab stays mounted) */
  otherTabLabel?: string;
}) {
  const [inView, setInView] = useState<Set<string>>(new Set());

  const quals = useMemo(
    () => sortedMatches.filter((m) => m.comp_level === CompLevel.QM),
    [sortedMatches],
  );

  const elims = useMemo(
    () => sortedMatches.filter((m) => m.comp_level !== CompLevel.QM),
    [sortedMatches],
  );

  const hasQuals = quals.length > 0;

  const leftSideMatches = hasQuals ? (
    <SimpleMatchRowsWithBreaks
      matches={quals}
      event={event}
      breakers={[
        END_OF_DAY_BREAKER,
        START_OF_QUALS_BREAKER,
        CHANGE_IN_COMP_LEVEL_BREAKER,
      ]}
      nexusStatusByKey={nexusStatusByKey}
    />
  ) : null;

  const rightSideElims =
    elims.length > 0 ? (
      <SimpleMatchRowsWithBreaks
        matches={elims}
        event={event}
        breakers={[
          END_OF_DAY_BREAKER,
          START_OF_ELIMS_BREAKER,
          CHANGE_IN_COMP_LEVEL_BREAKER,
          CHANGE_IN_DOUBLE_ELIM_ROUND_BREAKER,
        ]}
        nexusStatusByKey={nexusStatusByKey}
      />
    ) : null;

  const showDoubleElim8Bracket =
    alliances.length > 0 &&
    event.playoff_type === PlayoffType.DOUBLE_ELIM_8_TEAM;

  const showDoubleElim4Bracket =
    alliances.length > 0 &&
    event.playoff_type === PlayoffType.DOUBLE_ELIM_4_TEAM;

  const showTraditionalBracket =
    alliances.length > 0 && TRADITIONAL_BRACKET_TYPES.has(event.playoff_type);

  const isRoundRobin = ROUND_ROBIN_TYPES.has(event.playoff_type);
  const isAverageScorePlayoff =
    event.playoff_type === PlayoffType.AVG_SCORE_8_TEAM;

  const playoffAdvancementQuery = useQuery({
    ...getEventPlayoffAdvancementOptions({ path: { event_key: event.key } }),
    staleTime: staleTimeForYear(event.year),
    enabled: isRoundRobin || isAverageScorePlayoff,
  });

  const roundRobinAdvancement = playoffAdvancementQuery.data?.find(
    (level) => level.type === 'round_robin',
  );

  const hasBracket =
    showDoubleElim8Bracket || showDoubleElim4Bracket || showTraditionalBracket;

  const tocItems = [
    ...(hasQuals
      ? [{ slug: 'qual-matches', label: 'Qualification Matches' }]
      : []),
    ...(alliances.length > 0
      ? [{ slug: 'alliances', label: 'Alliances' }]
      : []),
    { slug: 'playoff-matches', label: 'Playoff Matches' },
    ...(hasBracket
      ? [{ slug: 'playoff-bracket', label: 'Playoff Bracket' }]
      : []),
  ];

  const isEinstein = !hasQuals && event.event_type === EventType.CMP_FINALS;

  const alliancesSection = alliances.length > 0 && (
    <TableOfContentsSection id="alliances" setInView={setInView}>
      <AllianceSelectionTable
        alliances={alliances}
        matches={elims}
        eventOver={isAfterEventEndDate(event)}
        year={event.year}
        remapTeams={event.remap_teams}
      />
      {isRoundRobin && playoffAdvancementQuery.isPending && (
        <LoadingSkeleton
          label="Loading round robin rankings"
          className="mt-4 h-48 w-full"
        />
      )}
      {roundRobinAdvancement && (
        <RoundRobinRankingsTable
          advancement={roundRobinAdvancement}
          year={event.year}
          remapTeams={event.remap_teams}
        />
      )}
    </TableOfContentsSection>
  );

  const playoffMatchesSection = (
    <TableOfContentsSection id="playoff-matches" setInView={setInView}>
      <h2 className="mb-2 text-xl font-medium">Playoff Matches</h2>
      {rightSideElims}
      {isAverageScorePlayoff && playoffAdvancementQuery.isPending && (
        <LoadingSkeleton
          label="Loading playoff advancement"
          className="h-48 w-full"
        />
      )}
      {isAverageScorePlayoff && playoffAdvancementQuery.data && (
        <PlayoffAdvancement2015Table
          advancements={playoffAdvancementQuery.data}
          year={event.year}
        />
      )}
    </TableOfContentsSection>
  );

  return (
    <>
      {(sortedMatches.length > 0 || alliances.length > 0) && (
        <TableOfContents
          tocItems={tocItems}
          inView={inView}
          mobileOnly
          inactiveLabel={otherTabLabel}
        />
      )}

      <div className="flex flex-wrap gap-4 lg:flex-nowrap">
        {hasQuals && (
          <TableOfContentsSection
            id="qual-matches"
            setInView={setInView}
            className="min-w-0 basis-full lg:basis-1/2"
          >
            <h2 className="mb-2 text-xl font-medium">Qualification Matches</h2>
            <QualMatchesCollapse matches={quals} hasElims={elims.length > 0}>
              {leftSideMatches}
            </QualMatchesCollapse>
          </TableOfContentsSection>
        )}

        {isEinstein ? (
          <>
            <div className="min-w-0 basis-full lg:basis-1/2">
              {playoffMatchesSection}
            </div>
            <div className="min-w-0 basis-full lg:basis-1/2">
              {alliancesSection}
            </div>
          </>
        ) : (
          <div
            className={`min-w-0 basis-full space-y-4
              ${hasQuals ? 'lg:basis-1/2' : ''}`}
          >
            {alliancesSection}
            {playoffMatchesSection}
          </div>
        )}
      </div>

      {showDoubleElim8Bracket && (
        <TableOfContentsSection id="playoff-bracket" setInView={setInView}>
          <EliminationBracket
            alliances={alliances}
            matches={elims}
            event={event}
          />
        </TableOfContentsSection>
      )}

      {showDoubleElim4Bracket && (
        <TableOfContentsSection id="playoff-bracket" setInView={setInView}>
          <DoubleElim4TeamBracket
            alliances={alliances}
            matches={elims}
            event={event}
          />
        </TableOfContentsSection>
      )}

      {showTraditionalBracket && (
        <TableOfContentsSection id="playoff-bracket" setInView={setInView}>
          <TraditionalBracket
            alliances={alliances}
            matches={elims}
            event={event}
          />
        </TableOfContentsSection>
      )}
    </>
  );
}

function TabSkeleton({ label }: { label: string }) {
  return <LoadingSkeleton label={label} className="h-64 w-full" />;
}

function AwardsTab({ awards }: { awards: Award[] }) {
  return (
    <div className="flex flex-wrap-reverse">
      <div className="mt-1 flow-root w-full">
        <dl className="divide-y text-sm">
          {awards.toSorted(sortAwardsComparator).map((award) => (
            <div
              key={award.name}
              className="grid grid-cols-1 gap-1 py-2 sm:grid-cols-3 sm:gap-4
                sm:px-4"
            >
              <dt className="font-medium sm:col-span-2">{award.name}</dt>
              <dd className="text-muted-foreground sm:text-right">
                {award.recipient_list
                  .toSorted((a, b) =>
                    sortTeamKeysComparator(
                      a.team_key ?? '0',
                      b.team_key ?? '0',
                    ),
                  )
                  .map((r, i) => [
                    i > 0 &&
                      (r.awardee ? (
                        <br
                          key={`br-${award.award_type}-${r.awardee}-${r.team_key}`}
                        />
                      ) : (
                        ', '
                      )),
                    <AwardRecipientLink
                      recipient={r}
                      key={`${award.award_type}-${r.awardee}-${r.team_key}`}
                      year={award.year}
                    />,
                  ])}
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}

function DistrictPointsTab({
  districtPoints,
  year,
}: {
  districtPoints: EventDistrictPoints;
  year: number;
}) {
  const columns: TbaColumnDef<{
    teamKey: string;
    qualPoints: number;
    elimPoints: number;
    alliancePoints: number;
    awardPoints: number;
    total: number;
  }>[] = [
    {
      header: 'Team',
      accessorFn: (row) => row.teamKey,
      cell: (cell) => (
        <TeamLink teamOrKey={cell.getValue<string>()} year={year}>
          {cell.getValue<string>().substring(3)}
        </TeamLink>
      ),
    },
    {
      header: 'Qual',
      accessorFn: (row) => row.qualPoints,
    },
    {
      header: 'Elim',
      accessorFn: (row) => row.elimPoints,
    },
    {
      header: 'Alliance',
      accessorFn: (row) => row.alliancePoints,
    },
    {
      header: 'Award',
      accessorFn: (row) => row.awardPoints,
    },
    {
      header: 'Total',
      accessorFn: (row) => row.total,
    },
  ];

  const data = Object.entries(districtPoints.points)
    .map(([teamKey, points]) => ({
      teamKey,
      qualPoints: points.qual_points,
      elimPoints: points.elim_points,
      alliancePoints: points.alliance_points,
      awardPoints: points.award_points,
      total: points.total,
    }))
    .sort((a, b) => b.total - a.total);

  return <DataTable columns={columns} data={data} />;
}

function ChampsQualPointsTab({
  teams,
  champsPoolPoints,
  advancement,
  eventKey,
  eventWeek,
  year,
}: {
  teams: Team[];
  champsPoolPoints: EventDistrictPoints | null;
  advancement: { [key: string]: RegionalAdvancement } | null;
  eventKey: string;
  eventWeek: number | null;
  year: number;
}) {
  interface RowData {
    teamKey: string;
    qualPoints: number;
    elimPoints: number;
    alliancePoints: number;
    awardPoints: number;
    total: number;
    advancement: RegionalAdvancement | null;
  }

  const hasPoints = champsPoolPoints !== null;

  const columns: TbaColumnDef<RowData>[] = [
    {
      header: 'Team',
      accessorFn: (row) => row.teamKey,
      cell: (cell) => (
        <TeamLinkWithTooltip teamKey={cell.getValue<string>()} year={year} />
      ),
    },
    ...(hasPoints
      ? ([
          { header: 'Qual', accessorFn: (row) => row.qualPoints },
          { header: 'Playoff', accessorFn: (row) => row.elimPoints },
          { header: 'Alliance', accessorFn: (row) => row.alliancePoints },
          { header: 'Award', accessorFn: (row) => row.awardPoints },
          { header: 'Total', accessorFn: (row) => row.total },
        ] satisfies TbaColumnDef<RowData>[])
      : []),
    {
      header: 'CMP Advancement',
      accessorFn: (row) => row.advancement,
      cell: (cell) => {
        const adv = cell.getValue<RegionalAdvancement | null>();
        if (!adv) return null;
        if (adv.cmp_status === 'PreQualified') {
          return (
            <Badge variant="secondary" className="whitespace-nowrap">
              Pre-Qualified
            </Badge>
          );
        }
        if (adv.cmp_status === 'EventQualified') {
          if (eventWeek !== null && adv.qualifying_pool_week !== undefined) {
            if (adv.qualifying_pool_week != eventWeek + 1) {
              return (
                <Badge variant="secondary" className="whitespace-nowrap">
                  {adv.qualifying_event ? (
                    <EventLink eventOrKey={adv.qualifying_event}>
                      {adv.qualifying_event} (W{adv.qualifying_pool_week})
                    </EventLink>
                  ) : (
                    `Wk ${adv.qualifying_pool_week}`
                  )}
                </Badge>
              );
            }
          } else if (adv.qualifying_event !== eventKey) {
            return (
              <Badge variant="secondary" className="whitespace-nowrap">
                {adv.qualifying_event ? (
                  <EventLink eventOrKey={adv.qualifying_event}>
                    {adv.qualifying_event}
                  </EventLink>
                ) : (
                  'Qualified'
                )}
              </Badge>
            );
          }
          return (
            <Badge variant="default" className="whitespace-nowrap">
              {adv.qualifying_award_name ?? 'Event Qualified'}
            </Badge>
          );
        }
        if (adv.cmp_status === 'PoolQualified') {
          const isPast =
            eventWeek !== null &&
            adv.qualifying_pool_week !== undefined &&
            adv.qualifying_pool_week < eventWeek + 1;
          return (
            <Badge
              variant={isPast ? 'secondary' : 'default'}
              className="whitespace-nowrap"
            >
              Wk {adv.qualifying_pool_week} Pool
            </Badge>
          );
        }
        if (adv.cmp_status === 'Declined') {
          return (
            <Badge variant="secondary" className="whitespace-nowrap">
              Declined
            </Badge>
          );
        }
        return null;
      },
    },
  ];

  const data = teams
    .map((team) => {
      const points = champsPoolPoints?.points[team.key];
      return {
        teamKey: team.key,
        qualPoints: points?.qual_points ?? 0,
        elimPoints: points?.elim_points ?? 0,
        alliancePoints: points?.alliance_points ?? 0,
        awardPoints: points?.award_points ?? 0,
        total: points?.total ?? 0,
        advancement: advancement?.[team.key] ?? null,
      };
    })
    .sort((a, b) =>
      hasPoints
        ? b.total - a.total
        : parseInt(a.teamKey.substring(3)) - parseInt(b.teamKey.substring(3)),
    );

  return (
    <>
      {year >= 2025 && (
        <div className="mb-2 text-right text-sm">
          <Link to="/events/regional/{-$year}" params={{ year: String(year) }}>
            Full regional pool rankings
          </Link>
        </div>
      )}
      <DataTable columns={columns} data={data} />
    </>
  );
}

function MediaTab({
  webcasts,
  media,
  eventKey,
}: {
  webcasts: Webcast[];
  media: Media[];
  eventKey: string;
}) {
  const youtubeWebcasts = webcasts.filter((w) => w.type === 'youtube');
  const otherWebcasts = webcasts.filter((w) => w.type !== 'youtube');
  const videos = getEventVideos(media);
  const albums = getSmugmugAlbums(media);

  return (
    <div className="space-y-8">
      <div className="space-y-4">
        <div className="flex items-center justify-between gap-4">
          <h1 className="text-2xl font-bold">Webcasts</h1>
          <div className="flex flex-wrap justify-end gap-2">
            <Link
              to="/suggest/event/video"
              search={{ event_key: eventKey }}
              className={buttonVariants({ variant: 'secondary' })}
            >
              Add Match Videos
            </Link>
            <Link
              to="/suggest/event/media"
              search={{ event_key: eventKey }}
              className={buttonVariants()}
            >
              Add Event Media
            </Link>
          </div>
        </div>
        {webcasts.length > 0 ? (
          <>
            {youtubeWebcasts.length > 0 && (
              <div
                className="grid
                  grid-cols-[repeat(auto-fill,minmax(min(100%,22rem),1fr))]
                  gap-4"
              >
                {youtubeWebcasts.map((w) => (
                  <YoutubeEmbed
                    videoId={w.channel}
                    title={w.channel}
                    key={w.channel}
                  />
                ))}
              </div>
            )}
            {otherWebcasts.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {otherWebcasts.map((w) => (
                  <WebcastIcon webcast={w} key={w.channel} />
                ))}
              </div>
            )}
          </>
        ) : (
          <a
            href={`https://www.thebluealliance.com/suggest/event/webcast?event_key=${eventKey}`}
            className={buttonVariants({ variant: 'secondary' })}
          >
            Add Webcast
          </a>
        )}
      </div>

      {videos.length > 0 && (
        <div className="space-y-4">
          <h1 className="text-2xl font-bold">Videos</h1>
          <div
            className="grid
              grid-cols-[repeat(auto-fill,minmax(min(100%,22rem),1fr))] gap-4"
          >
            {videos.map((m) => (
              <YoutubeEmbed
                videoId={m.foreign_key}
                title={m.foreign_key}
                key={m.foreign_key}
              />
            ))}
          </div>
        </div>
      )}

      {albums.length > 0 && (
        <div className="space-y-4">
          <h1 className="text-2xl font-bold">Photo Galleries</h1>
          <SmugmugAlbumGallery albums={albums} />
        </div>
      )}
    </div>
  );
}
