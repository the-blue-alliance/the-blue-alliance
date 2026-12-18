# PWA Agent Guide

The Progressive Web App for The Blue Alliance (TanStack Start/Router, TanStack Query, Tailwind v4, Shadcn/Base UI).

## Conventions

- Every code change ships with tests.
- `tests/` holds only route-level Playwright specs, one file per route (`team.spec.ts`, `event.spec.ts`); `routes.spec.ts` is the exception, the smoke-test matrix for every route. Unit and component tests (Vitest, plus Testing Library for React) sit beside the file they cover: `app/foo/component.tsx` → `app/foo/component.test.ts`.
- Design mobile-first (see Data Loading and Performance).
- `app/api/tba/` is generated from the OpenAPI specs under `src/backend/web/static/swagger/`. Don't edit it by hand; run `./generate-api.sh` (or `make pwa-generate-api` from the repo root, in Docker). When a spec changes, regenerate in the same PR: CI's `Check API regeneration` diffs the committed client against a fresh run, and every production PWA deploy waits on that check.
- Use `Temporal` (polyfilled) instead of `Date` for all datetime handling; it's a strictly better API (`Temporal.PlainDate`, `Temporal.ZonedDateTime`, etc.).
- Page views are logged once, by `router.subscribe('onResolved', ...)` in `app/router.tsx`, so don't add page view tracking elsewhere. Tag every analytics event with `client_platform: 'pwa'`; it's a GA4 custom dimension.
- Import icons as `~icons/{collection}/{name}` (browse at [icon-sets.iconify.design](https://icon-sets.iconify.design/)).
- A new env var needs an example in `.env.example`, a type in `app/vite-env.d.ts`, and a validator in `vite.config.ts`. Local dev needs `VITE_TBA_API_READ_KEY` in `.env`.
- Pin npm packages to exact versions (`pnpm add` does this, via `saveExact`). Node and pnpm versions come from `mise.toml`; `ops/pwa/check_node_versions.sh --update` syncs the copies in `package.json` and the GAE yamls, and CI fails if they drift. Re-run `mise lock` after changing a pin.

## Data Loading and Performance

Design for a phone on a weak or congested mobile connection. The page should show its main content quickly, stay still while the rest loads, and respond to taps as soon as possible.

- **App Engine does not stream SSR responses.** It sends the whole response only when the server is done. With `@tanstack/react-router-ssr-query`, every query started during SSR delays the first byte, awaited or not, and its data is written into the HTML. "Start it now, don't await it" does not help on the server.
- **Decide which queries block.** A loader should await only the data the user came to see. Today the team page blocks on team, years participated, events, matches, awards, districts and media. The event page blocks on event, matches and alliances.
- **Keep blocking queries in one parallel round.** A query that needs another query's result (for example, per-event data that needs the event list) adds a full round trip to every page load. Make it non-blocking.
- **Load non-blocking data in the browser only.** Either let the component's `useQuery` fetch it, or prefetch it in the loader inside `if (!import.meta.env.SSR)` with `queryClient.prefetchQuery`.
- **Show a skeleton for every pending request.** Use `LoadingSkeleton` from `~/components/tba/loadingSkeleton` with a `label` such as `"Loading rank"`. It renders `<output aria-label>`, so screen readers announce it and tests can find it with `getByRole('status', { name: 'Loading rank' })`.
  - A disabled query (`enabled: false`) reports `isPending` forever. Check that the query is enabled before showing its skeleton.
  - A failed query should render as loaded and empty, so a skeleton never stays on screen.
- **Avoid layout shift.** Size each skeleton like the content it replaces. If a skeleton often collapses to nothing (a 250 px photo placeholder for a team with no photos) or the content's height is hard to predict, and the data is small and fits in the first parallel round, block on it instead. Keep layout shift in the first screen near 0.
- **Keep hydration fast.** Taps, tabs and menus do nothing until React hydrates, and hydration waits for the JavaScript to download. On Slow 4G, every 100 KB of gzipped JS adds about 0.5 s. Lazy-load anything not needed on the first screen, and avoid adding to the entry chunk.
- **Images share bandwidth with the JavaScript.** Serve images in the first screen at their display size, not a larger `srcset` option. Use `fetchPriority="high"` only for a small image that is the LCP element.
- **When you change what a page fetches or when, measure it** against a production build on a throttled phone profile, not the dev server. For example: Slow 4G (150 ms latency, 1.6 Mbps down) with a 4× CPU slowdown.

## Testing

Playwright runs tests whose names contain `mobile` on mobile viewports, and only those.

### Writing tests

#### Scope

- Test one behavior per test: one interaction, then one or two assertions. If describing it needs an "and", split it into two tests.
- Test the public interface. Do not reach into private helpers.
- Do not test the framework, the language, or third-party libraries.
- Every bug fix gets a test that fails before the fix and passes after.

#### Names

- Name the behavior, not the mechanism: `shows_error_when_email_is_blank`.
- State the condition and expected result. Avoid vague words like "works", "handles", or "correct".
- Never number tests (`test_case_3`, `checkout_flow_2`).
- If a test needs a comment to explain what it checks, rename the test.
- A failing test name alone should tell you what broke.

#### Body

- Setup and interaction can be as long as the scenario needs; assert once, at the end. To check three points in a flow, write three tests.
- No loops, conditionals, or try/catch in tests, except to assert an expected error.
- Assert what the user can perceive or do, through roles, accessible names, text, links, disabled state and ARIA attributes, so tests survive restyling. For example, assert that a highlighted item is selected, active or current, not its color or Tailwind class.
- Use browser-level screenshot or visual-regression tests only when appearance itself is the requirement under test.
- Assert on the actual value, not whether a mock was called, unless the call itself is the behavior. For network and loading behavior, see the section below — mock call lists are almost never the behavior.
- Do not assert on fields unrelated to the behavior under test.
- Inline test data where it is used. Prefer literal values over computed ones.

#### Network and loading behavior

- Test what the user can see or do, or what the browser actually requests relative to a user action. Do not test how fetching is wired.
- Forbidden patterns (examples of bad tests):
  - "`getTeams` is a blocking call" / "`getImages` is not a blocking call"
  - "Foo is lazily loaded" / "prefetches X" / "starts `getEventRankings`"
  - Asserting `ensureQueryData` / `prefetchQuery` / query-fn mock call lists or `_id`s
  - Asserting `loading="lazy"`, `fetchpriority`, dynamic chunk URLs, or `requestIdleCallback` option values
- Allowed patterns:
  - **Loader unit tests**: return shape, redirects, not-found, tolerance of failed secondary fetches — never which queries were started or awaited
  - **Playwright**: observe real requests or visible content relative to navigation / hover / tab click (mirror `tests/event.spec.ts` `does not request … on page load` / `requests … when …`)
  - **Component tests**: placeholder then content appears; content withheld until near viewport — not the scheduling API

#### Mocking the TBA API

- **Vitest**: every request goes through MSW, and a request without a handler fails the test. Use `mockTbaApi(sdkFn, options, body)` or `mockTbaApiWith(sdkFn, options, resolver)` from `~/test/msw`, and `renderWithClient` / `renderHookWithClient` from `~/test/render`. Do not `vi.mock` the generated API modules.
- **Playwright**: import `test` and `expect` from `./fixtures` and call `mockTba(sdkFn, options, body)` before `page.goto`. It mocks the request for both the SSR render and the browser. Every TBA API request a test doesn't mock returns 404, so no test reaches production; CI runs Playwright with a dummy read key, so anything that slips past the mocks (such as `route.continue()`) fails. Stub only what the test needs to pass: the data it asserts on, the requests whose 404 would break the page (a loader that doesn't catch failures), and the data that makes the page reach the behavior under test (events, so the page requests the alliances a test is hanging). Don't stub a request whose 404 the page already treats as empty. Every test also gets `/status` stubbed with `tests/mocks/data/status.json`; call `mockTba(getStatus, ...)` to override it. A page that loads nothing but `/status` needs no `mockTba` call. Use `page.request`, not the standalone `request` fixture, for direct HTTP requests: only `page.request` carries the cookie that ties the server render to the test's mocks.
- **Stub any data a test asserts on that production can change**: the current season, live events, rankings, or anything else that is not settled history. Otherwise a season rollover or a data fix breaks CI.
- Both helpers take the generated SDK function (`getEventsByYear`, `getTeam`, ...), so the URL follows the regenerated client and `pnpm typecheck` checks the body against the endpoint's response type. `mockTba` also validates the body with the endpoint's generated zod schema when it is registered, so a bad fixture fails on that line with a `ZodError` naming the field.
- **Bodies longer than about 10 lines go in a JSON file named after the API route**, under `tests/mocks/data/`: `/events/2025` → `tests/mocks/data/events/2025.json`, `/team/frc604` → `tests/mocks/data/team/frc604.json`.
  - Save the full, unmodified production response. Do not trim it by hand: `curl -H "X-TBA-Auth-Key: $VITE_TBA_API_READ_KEY" https://www.thebluealliance.com/api/v3/events/2025`.
  - To add a variant, put a short note between the route and `.json`: `/event/2026nytr/matches` partway through the event → `tests/mocks/data/event/2026nytr/matches.partial.json`. Start from the production response and change only what the note says. A file without a note is always the unmodified response.
  - Import it with `with { type: 'json' }`, because Playwright loads specs as native ESM.
  - Pass it without a cast. `mockTba` types the body with string and number literals widened, because JSON imports lose them (a webcast's `type` becomes `string`); the zod check enforces the exact values.

```ts
import { getDistrictsByYear, getEventsByYear } from '~/api/tba/read';

import { expect, test } from './fixtures';
import districts2025 from './mocks/data/districts/2025.json' with { type: 'json' };
import events2025 from './mocks/data/events/2025.json' with { type: 'json' };

test('drops the parent event name from division rows', async ({
  page,
  mockTba,
}) => {
  await mockTba(getEventsByYear, { path: { year: 2025 } }, events2025);
  await mockTba(getDistrictsByYear, { path: { year: 2025 } }, districts2025);

  await page.goto('/events/2025');

  await expect(
    page.getByRole('link', { name: 'Mercury Division', exact: true }),
  ).toBeVisible();
});
```

#### Isolation

- Each test runs alone, in any order, with no shared mutable state.
- Tests must not depend on the real clock, the machine's time zone, or its locale. CI runs in UTC and dev machines do not, so a test that passes locally can fail on CI, or fail only at certain times of day.
- Pin the current time and the local zone by stubbing the APIs the code reads, for example `vi.spyOn(Temporal.Now, 'instant').mockReturnValue(...)` and `vi.spyOn(Temporal.Now, 'timeZoneId').mockReturnValue(...)`, then restore them in `afterEach`. Fake timers do not move the native `Temporal`.
- Use fixed, literal dates and assert literal expected strings. Do not build targets from `Temporal.Now` or format the expected value with the same API the code uses.
- Pick a stubbed zone whose calendar date differs from the event's zone, so the test proves the code uses the zone it should.
- Use `beforeEach` for shared navigation and setup when every test in a
  `describe` block starts from the same route and state. Keep
  behavior-specific setup inside each test.
- Extract shared navigation and setup into named helpers (`loginAs(user)`,
  `addItemToCart(sku)`) when tests need different routes or preconditions.
  Helpers may click, type, and navigate, but must not assert.
- Duplication in tests is fine. Copy-paste beats a helper that hides what is being tested.

#### Parameterized tests

- Same interaction, different inputs, and the same expected shape means one parameterized test, with one case per input.
- Give each case a descriptive name and include it in the generated test title. In Vitest, use `test.each` with a `%s` label or a `{name, input, expected}` table.
- The body must be identical for every case. If one input needs an extra click or a different assertion, make it its own test.
- Do not branch on the parameter inside the body. An `if (input.type === ...)` means these are two tests wearing a costume.
- Do not compute expected values from the input. Write the expected value literally for each case, even when repetitive.

For Playwright route specs, which do not provide Vitest's `test.each`, prefer an inline array of named tuple cases followed by `.forEach`:

```ts
[
  ['Facebook', 'https://www.facebook.com/frc604'],
  ['GitHub', 'https://github.com/frc604'],
].forEach(([name, expectedHref]) => {
  test(`links to the ${name} profile`, async ({ page }) => {
    await expect(profileLink(page, name)).toHaveAttribute('href', expectedHref);
  });
});
```

Keep one-use case data next to the `.forEach`; extract it only when the same cases are reused. Use the `.forEach` callback index for positional selectors such as `.nth(index)` instead of storing a duplicate index in each tuple. Keep generated test bodies identical and branch-free; loops and conditionals belong in test generation or named helpers, not in the test body.

## PR screenshots

PRs that change what a user sees include a before/after/diff screenshot table; the `pr-screenshots` skill has the steps. For PWA layout changes, check Tailwind's breakpoints (640, 768, 1024, 1280, 1536) as well as the standard widths.

## Running

```bash
pnpm run dev              # Development server
pnpm run typecheck        # Type checking
pnpm run lint             # Lint code
pnpm run format:fix       # Prettier, including import and Tailwind class order; run before pushing, CI checks it
pnpm test                 # Vitest
pnpm exec playwright test # Playwright route tests
pnpm run lighthouse /event/2024mil --repeat 25 --warmup 2  # Lighthouse metrics for one route, median/p90/stddev over N runs, discarding warmup runs first (needs a prior `pnpm run build`); add --report out.html for the full Lighthouse report
```
