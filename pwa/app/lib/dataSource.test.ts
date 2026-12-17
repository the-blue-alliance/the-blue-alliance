import { describe, expect, test } from 'vitest';

import {
  getDataSource,
  resolveLocalDevUrl,
  setDataSource,
} from '~/lib/dataSource';
import { getDisplayName, getInitials } from '~/lib/profileUtils';

function fakeStorage(initial: Record<string, string> = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => void store.set(key, value),
  };
}

// import.meta.env.DEV is true under vitest, so the dev-only gate is open here
describe.concurrent('dataSource', () => {
  test('defaults to prod', () => {
    expect(getDataSource(fakeStorage())).toBe('prod');
  });

  test('reads a stored local preference', () => {
    expect(getDataSource(fakeStorage({ 'tba-data-source': 'local' }))).toBe(
      'local',
    );
  });

  test('ignores garbage values', () => {
    expect(getDataSource(fakeStorage({ 'tba-data-source': 'nonsense' }))).toBe(
      'prod',
    );
  });

  test('round-trips through setDataSource', () => {
    const storage = fakeStorage();
    setDataSource('local', storage);
    expect(getDataSource(storage)).toBe('local');
    setDataSource('prod', storage);
    expect(getDataSource(storage)).toBe('prod');
  });

  test('prod on the server (no storage)', () => {
    expect(getDataSource(undefined)).toBe('prod');
  });
});

describe.concurrent('resolveLocalDevUrl', () => {
  test.each([
    [
      'rewrites localhost API URL to LAN IP',
      'http://localhost:8080/api/v3',
      '192.0.2.10',
      'http://192.0.2.10:8080/api/v3',
    ],
    [
      'rewrites localhost emulator URL without adding a trailing slash',
      'http://localhost:9099',
      '192.0.2.10',
      'http://192.0.2.10:9099',
    ],
    [
      'rewrites 127.0.0.1 URL to LAN hostname',
      'http://127.0.0.1:8080/api/moderation/v1',
      'tba-vm.local',
      'http://tba-vm.local:8080/api/moderation/v1',
    ],
    [
      'brackets IPv6 browser hostnames',
      'http://localhost:8080/api/v3',
      '::1',
      'http://[::1]:8080/api/v3',
    ],
    [
      'handles already-bracketed IPv6 browser hostnames',
      'http://localhost:8080/api/v3',
      '[::1]',
      'http://[::1]:8080/api/v3',
    ],
    [
      'preserves query string ending with slash',
      'http://localhost:8080/api/v3?next=/',
      '192.0.2.10',
      'http://192.0.2.10:8080/api/v3?next=/',
    ],
    [
      'preserves explicit trailing slash',
      'http://localhost:8080/clientapi/tbaClient/v9/',
      '192.0.2.10',
      'http://192.0.2.10:8080/clientapi/tbaClient/v9/',
    ],
    [
      'leaves non-loopback URLs unchanged',
      'https://www.thebluealliance.com/api/v3',
      '192.0.2.10',
      'https://www.thebluealliance.com/api/v3',
    ],
    [
      'leaves URL unchanged when browser hostname is unavailable (SSR)',
      'http://localhost:8080/api/v3',
      undefined,
      'http://localhost:8080/api/v3',
    ],
    [
      'leaves URL unchanged when browser hostname is empty',
      'http://localhost:8080/api/v3',
      '',
      'http://localhost:8080/api/v3',
    ],
    ['leaves non-URL values unchanged', 'not-a-url', '192.0.2.10', 'not-a-url'],
  ])('%s', (_label, rawUrl, browserHostname, expected) => {
    expect(resolveLocalDevUrl(rawUrl, browserHostname)).toBe(expected);
  });

  test('defaults to window.location.hostname when omitted', () => {
    expect(resolveLocalDevUrl('http://localhost:8080/api/v3')).toBe(
      'http://localhost:8080/api/v3',
    );
  });
});

describe.concurrent('getInitials', () => {
  test('two-word names use first and last initials', () => {
    expect(getInitials('Greg Marra', null)).toBe('GM');
    expect(getInitials('Ada Byron Lovelace', null)).toBe('AL');
  });

  test('single names use one initial', () => {
    expect(getInitials('greg', null)).toBe('G');
  });

  test('falls back to email, then ?', () => {
    expect(getInitials(null, 'moderator@example.com')).toBe('M');
    expect(getInitials('', '')).toBe('?');
    expect(getInitials(undefined, undefined)).toBe('?');
  });
});

describe.concurrent('getDisplayName', () => {
  test('uses the display name when present', () => {
    expect(getDisplayName({ displayName: 'Greg Marra' })).toBe('Greg Marra');
  });

  test('falls back for missing or blank names', () => {
    expect(getDisplayName({ displayName: null })).toBe('TBA Account');
    expect(getDisplayName({ displayName: '  ' })).toBe('TBA Account');
  });
});
