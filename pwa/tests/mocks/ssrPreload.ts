import { http, passthrough } from 'msw';
import { setupServer } from 'msw/node';
import { AsyncLocalStorage } from 'node:async_hooks';
import { subscribe } from 'node:diagnostics_channel';
import { type IncomingMessage, createServer } from 'node:http';
import { text } from 'node:stream/consumers';

import type { SsrTestSetup, TbaRequestKey } from '~/test/tbaRequest';

import { readRecordedResponse } from './recorded.ts';

globalThis.__TBA_E2E_MOCKS__ = true;

const testIds = new AsyncLocalStorage<string | undefined>();
const setupByTest = new Map<string, SsrTestSetup>();
const unmockedByTest = new Map<string, TbaRequestKey[]>();

// The Temporal polyfill reads Date.now(), so this pins Temporal.Now as well.
const RealDate = Date;
const now = () =>
  setupByTest.get(testIds.getStore() ?? '')?.epochMilliseconds ??
  RealDate.now();
globalThis.Date = new Proxy(RealDate, {
  construct: (target, args, newTarget) =>
    Reflect.construct(target, args.length > 0 ? args : [now()], newTarget),
  apply: () => new RealDate(now()).toString(),
  get: (target, property, receiver) =>
    property === 'now' ? now : Reflect.get(target, property, receiver),
});

// Published synchronously right before the server emits 'request', so
// enterWith scopes the whole SSR render to this test without touching server.ts.
subscribe('http.server.request.start', (message) => {
  const { request } = message as { request: IncomingMessage };
  testIds.enterWith(
    /(?:^|; )e2e-test-id=([^;]+)/.exec(request.headers.cookie ?? '')?.[1],
  );
});

setupServer(
  http.all('*/api/v3/*', async ({ request }) => {
    const testId = testIds.getStore() ?? '';
    const setup = setupByTest.get(testId);
    const path = new URL(request.url).pathname.replace(/^\/api\/v3/, '');
    const mock =
      setup?.mocks.findLast(
        (m) => m.method === request.method && m.path === path,
      ) ??
      (setup && request.method === 'GET'
        ? await readRecordedResponse(path)
        : undefined);
    if (mock) {
      return Response.json(mock.body, { status: mock.status });
    }
    unmockedByTest.get(testId)?.push({ method: request.method, path });
    return passthrough();
  }),
).listen({ onUnhandledFrame: 'bypass' });

createServer(async (req, res) => {
  const testId = new URL(req.url ?? '', 'http://localhost').pathname.slice(1);
  if (req.method === 'PUT') {
    setupByTest.set(testId, JSON.parse(await text(req)));
    unmockedByTest.set(testId, unmockedByTest.get(testId) ?? []);
    res.writeHead(204).end();
  } else if (req.method === 'GET') {
    res
      .writeHead(200, { 'Content-Type': 'application/json' })
      .end(JSON.stringify(unmockedByTest.get(testId) ?? []));
  } else {
    setupByTest.delete(testId);
    unmockedByTest.delete(testId);
    res.writeHead(204).end();
  }
}).listen(3001);
