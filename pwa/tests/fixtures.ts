import { type NetworkFixture, defineNetworkFixture } from '@msw/playwright';
import { test as base } from '@playwright/test';
import { HttpResponse, http, passthrough } from 'msw';
import { Temporal } from 'temporal-polyfill';

import { getSearchIndex, getSponsors } from '~/api/tba/read';
import {
  type SdkData,
  type SdkFn,
  type SdkOptions,
  type SsrMock,
  type SsrTestSetup,
  type TbaRequestKey,
  describeTbaRequest,
} from '~/test/tbaRequest';

import { recordTbaResponses } from './mocks/record';
import { readRecordedResponse } from './mocks/recorded';

export type MockTba = <F extends SdkFn>(
  sdkFn: F,
  options: SdkOptions<F>,
  body: SdkData<F>,
) => Promise<void>;

export const test = base.extend<{
  now: string;
  tbaStrict: boolean;
  network: NetworkFixture;
  mockTba: MockTba;
}>({
  now: ['2026-12-13T17:00:00Z', { option: true }],
  tbaStrict: [false, { option: true }],
  network: async ({ context }, use) => {
    const network = defineNetworkFixture({
      context,
      handlers: [],
      onUnhandledFrame: 'bypass',
    });
    await network.enable();
    await use(network);
    await network.disable();
  },
  mockTba: [
    async ({ context, network, now, page, tbaStrict }, use) => {
      const mockId = crypto.randomUUID();
      const { epochMilliseconds } = Temporal.Instant.from(now);
      await page.clock.setFixedTime(epochMilliseconds);
      const controlUrl = `http://localhost:3001/${mockId}`;
      const ssrMocks: SsrMock[] = [];
      const browserUnmocked: TbaRequestKey[] = [];
      await context.addCookies([
        {
          name: 'e2e-test-id',
          value: mockId,
          domain: 'localhost',
          path: '/',
        },
      ]);
      const publishSsrSetup = () =>
        fetch(controlUrl, {
          method: 'PUT',
          body: JSON.stringify({
            epochMilliseconds,
            mocks: ssrMocks,
          } satisfies SsrTestSetup),
        });
      await publishSsrSetup();
      network.use(
        http.all('*/api/v3/*', async ({ request }) => {
          const path = new URL(request.url).pathname.replace(/^\/api\/v3/, '');
          const recorded =
            request.method === 'GET'
              ? await readRecordedResponse(path)
              : undefined;
          if (recorded) {
            return HttpResponse.json(recorded.body, {
              status: recorded.status,
            });
          }
          browserUnmocked.push({ method: request.method, path });
          return passthrough();
        }),
      );
      const mockTba: MockTba = async (sdkFn, options, body) => {
        const { method, path, validateResponse } = describeTbaRequest(
          sdkFn,
          options,
        );
        await validateResponse(body);
        ssrMocks.push({
          method: method.toUpperCase(),
          path,
          status: 200,
          body,
        });
        await publishSsrSetup();
        network.use(
          http[method](`*/api/v3${path}`, () => HttpResponse.json(body)),
        );
      };
      await mockTba(getSponsors, {}, { sponsors: [] });
      await mockTba(getSearchIndex, {}, { teams: [], events: [] });

      await use(mockTba);

      if (process.env.TBA_RECORD) {
        // Requests made after hydration can outlast a short test.
        await page
          .waitForLoadState('networkidle', { timeout: 5000 })
          .catch(() => undefined);
      }

      const ssrUnmocked: TbaRequestKey[] = await (
        await fetch(controlUrl)
      ).json();
      await fetch(controlUrl, { method: 'DELETE' });
      const unmocked = [
        ...new Map(
          [...ssrUnmocked, ...browserUnmocked].map((request) => [
            `${request.method} ${request.path}`,
            request,
          ]),
        ).values(),
      ];
      if (process.env.TBA_RECORD) {
        for (const message of await recordTbaResponses(unmocked)) {
          console.log(message);
        }
      } else if (tbaStrict && unmocked.length > 0) {
        throw new Error(
          [
            'Unmocked TBA API requests. Save production responses with TBA_RECORD=1, or mock them with mockTba:',
            ...unmocked.map(({ method, path }) => `  ${method} ${path}`),
          ].join('\n'),
        );
      }
    },
    { auto: true },
  ],
});

export { expect } from '@playwright/test';
