import { type NetworkFixture, defineNetworkFixture } from '@msw/playwright';
import { test as base } from '@playwright/test';
import { HttpResponse, http } from 'msw';

import { getStatus } from '~/api/tba/read';
import {
  type SdkData,
  type SdkFn,
  type SdkOptions,
  type SsrMock,
  describeTbaRequest,
} from '~/test/tbaRequest';

import status from './mocks/data/status.json' with { type: 'json' };

type Widen<T> = T extends string
  ? string
  : T extends number
    ? number
    : T extends readonly (infer U)[]
      ? Widen<U>[]
      : T extends object
        ? string extends keyof T
          ? { [key: string]: Widen<T[keyof T]> | undefined }
          : { [K in keyof T]: Widen<T[K]> }
        : T;

export type MockTba = <F extends SdkFn>(
  sdkFn: F,
  options: SdkOptions<F>,
  body: Widen<SdkData<F>>,
) => Promise<void>;

export const test = base.extend<{ network: NetworkFixture; mockTba: MockTba }>({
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
  mockTba: async ({ context, network }, use) => {
    const mockId = crypto.randomUUID();
    const controlUrl = `http://localhost:3001/${mockId}`;
    const ssrMocks: SsrMock[] = [];
    await context.addCookies([
      {
        name: 'e2e-test-id',
        value: mockId,
        domain: 'localhost',
        path: '/',
      },
    ]);
    const register: MockTba = async (sdkFn, options, body) => {
      const { method, path, validateResponse } = describeTbaRequest(
        sdkFn,
        options,
      );
      await validateResponse(body);
      ssrMocks.push({ method: method.toUpperCase(), path, body });
      await fetch(controlUrl, {
        method: 'PUT',
        body: JSON.stringify(ssrMocks),
      });
      network.use(
        http[method](`*/api/v3${path}`, () => HttpResponse.json(body)),
      );
    };
    await use(async (sdkFn, options, body) => {
      if (ssrMocks.length === 0) {
        network.use(
          http.all('*/api/v3/*', () => new HttpResponse(null, { status: 404 })),
        );
        await register(getStatus, {}, status);
      }
      await register(sdkFn, options, body);
    });
    await fetch(controlUrl, { method: 'DELETE' });
  },
});

export { expect } from '@playwright/test';
