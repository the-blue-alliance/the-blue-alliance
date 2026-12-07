import { useSuspenseQueries } from '@tanstack/react-query';
import { createFileRoute } from '@tanstack/react-router';
import { Temporal } from 'temporal-polyfill';

import { getEventsByYearOptions } from '~/api/tba/read/@tanstack/react-query.gen';
import EventListTable from '~/components/tba/eventListTable';
import { KickoffCountdown } from '~/components/tba/kickoffCountdown';
import { getCurrentWeekEvents, getCurrentWeekSeasons } from '~/lib/eventUtils';
import { getKickoffCountdownTarget } from '~/lib/kickoffUtils';
import { publicCacheControlHeaders } from '~/lib/utils';

export const Route = createFileRoute('/')({
  loader: async ({ context: { queryClient, currentSeason } }) => {
    await Promise.all(
      getCurrentWeekSeasons(currentSeason).map((year) =>
        queryClient.ensureQueryData(getEventsByYearOptions({ path: { year } })),
      ),
    );
  },
  headers: publicCacheControlHeaders(),
  component: Home,
}); // v8 ignore start -- TanStack Router's dev-only HMR code maps to this line
// v8 ignore stop

function Home() {
  const { currentSeason, status } = Route.useRouteContext();
  const events = useSuspenseQueries({
    queries: getCurrentWeekSeasons(currentSeason).map((year) =>
      getEventsByYearOptions({ path: { year } }),
    ),
    combine: (results) => results.flatMap((result) => result.data),
  });
  const weekEvents = getCurrentWeekEvents(events);
  const kickoff = getKickoffCountdownTarget(
    status.kickoff_datetime,
    Temporal.Now.instant(),
  );

  return (
    <div>
      {kickoff !== null && (
        <div className="mt-5">
          <KickoffCountdown kickoffDateTimeEST={kickoff} />
        </div>
      )}

      <h1 className="mb-3 text-4xl">This Week&apos;s Events</h1>
      {weekEvents.length > 0 ? (
        <EventListTable events={weekEvents} />
      ) : (
        <p className="text-muted-foreground">No events this week.</p>
      )}
    </div>
  );
}
