import { http, passthrough } from 'msw';
import { setupServer } from 'msw/node';
import { AsyncLocalStorage } from 'node:async_hooks';
import { subscribe } from 'node:diagnostics_channel';
import { type IncomingMessage, createServer } from 'node:http';
import { text } from 'node:stream/consumers';

import type { SsrMock, TbaRequestKey } from '~/test/tbaRequest';

globalThis.__TBA_E2E_MOCKS__ = true;

const testIds = new AsyncLocalStorage<string | undefined>();
const mocksByTest = new Map<string, SsrMock[]>();
const unmockedByTest = new Map<string, TbaRequestKey[]>();

// Published synchronously right before the server emits 'request', so
// enterWith scopes the whole SSR render to this test without touching server.ts.
subscribe('http.server.request.start', (message) => {
  const { request } = message as { request: IncomingMessage };
  testIds.enterWith(
    /(?:^|; )e2e-test-id=([^;]+)/.exec(request.headers.cookie ?? '')?.[1],
  );
});

setupServer(
  http.all('*/api/v3/*', ({ request }) => {
    const testId = testIds.getStore() ?? '';
    const path = new URL(request.url).pathname.replace(/^\/api\/v3/, '');
    const mock = mocksByTest
      .get(testId)
      ?.findLast((m) => m.method === request.method && m.path === path);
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
    mocksByTest.set(testId, JSON.parse(await text(req)));
    unmockedByTest.set(testId, unmockedByTest.get(testId) ?? []);
    res.writeHead(204).end();
  } else if (req.method === 'GET') {
    res
      .writeHead(200, { 'Content-Type': 'application/json' })
      .end(JSON.stringify(unmockedByTest.get(testId) ?? []));
  } else {
    mocksByTest.delete(testId);
    unmockedByTest.delete(testId);
    res.writeHead(204).end();
  }
}).listen(3001);
