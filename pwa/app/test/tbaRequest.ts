import type { Client } from '~/api/tba/read/client';
import { client } from '~/api/tba/read/client.gen';
import * as sdk from '~/api/tba/read/sdk.gen';

export type SdkFn = (options: never) => Promise<{ data?: unknown }>;
export type SdkOptions<F extends SdkFn> = Omit<
  NonNullable<Parameters<F>[0]>,
  'body'
>;
export type SdkData<F extends SdkFn> = Exclude<
  Awaited<ReturnType<F>>['data'],
  undefined
>;

const methods = ['get', 'post', 'put', 'patch', 'delete'] as const;

export interface TbaRequest {
  method: (typeof methods)[number];
  path: string;
  validateResponse: (data: unknown) => Promise<unknown>;
}

export interface TbaRequestKey {
  method: string;
  path: string;
}

export interface SsrMock extends TbaRequestKey {
  status: number;
  body: unknown;
}

export interface SsrTestSetup {
  epochMilliseconds: number;
  mocks: SsrMock[];
}

type SdkRequest = Parameters<Client['get']>[0];

interface CapturedRequest {
  method: (typeof methods)[number];
  request: SdkRequest;
  validateResponse: (data: unknown) => Promise<unknown>;
}

function captureRequest(sdkFn: SdkFn, options: object): CapturedRequest {
  const captured: CapturedRequest[] = [];
  const recorder = Object.fromEntries(
    methods.map((method) => [
      method,
      (request: SdkRequest) => {
        captured.push({
          method,
          request,
          validateResponse:
            request.responseValidator ?? ((data) => Promise.resolve(data)),
        });
        return Promise.resolve({});
      },
    ]),
  );
  void sdkFn(Object.assign({}, options, { client: recorder }) as never);
  return captured[0];
}

export function describeTbaRequest<F extends SdkFn>(
  sdkFn: F,
  options: SdkOptions<F>,
): TbaRequest {
  const { method, request, validateResponse } = captureRequest(sdkFn, options);
  return {
    method,
    path: client.buildUrl({ ...request, baseUrl: '', query: {} }),
    validateResponse,
  };
}

export interface TbaEndpoint {
  url: string;
  validateResponse: (data: unknown) => Promise<unknown>;
}

// Fewest parameters first, so /team/{team_key}/events/simple wins over
// /team/{team_key}/events/{year} for /team/frc604/events/simple.
const getEndpoints = Object.values(sdk)
  .map((sdkFn) => captureRequest(sdkFn, {}))
  .filter(({ method }) => method === 'get')
  .map(({ request: { url }, validateResponse }) => ({
    url,
    validateResponse,
    pattern: new RegExp(`^${url.replaceAll(/\{[^}]+\}/g, '[^/]+')}$`),
    paramCount: url.split('{').length - 1,
  }))
  .toSorted((a, b) => a.paramCount - b.paramCount);

export function findTbaGetEndpoint(path: string): TbaEndpoint | undefined {
  return getEndpoints.find(({ pattern }) => pattern.test(path));
}
