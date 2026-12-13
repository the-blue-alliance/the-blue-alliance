import { globSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, test } from 'vitest';

import { findTbaGetEndpoint } from '~/test/tbaRequest';

const dataDir = join(import.meta.dirname, '../../tests/mocks/data');
const recordedFiles = globSync('**/*.json', { cwd: dataDir });
const recordedPath = (file: string) =>
  `/${file.replace(/(\.[^/.]+)?\.json$/, '')}`;

describe('findTbaGetEndpoint', () => {
  test.each([
    ['/team/frc604/events/simple', '/team/{team_key}/events/simple'],
    ['/team/frc604/events/2024', '/team/{team_key}/events/{year}'],
    ['/event/2024mil/matches', '/event/{event_key}/matches'],
  ])('matches %s to %s', (path, url) => {
    expect(findTbaGetEndpoint(path)?.url).toBe(url);
  });

  test('returns undefined for a path no endpoint serves', () => {
    expect(findTbaGetEndpoint('/not/an/endpoint')).toBeUndefined();
  });
});

describe('recorded responses', () => {
  test('each belongs to a TBA API endpoint', () => {
    expect(
      recordedFiles.filter((file) => !findTbaGetEndpoint(recordedPath(file))),
    ).toEqual([]);
  });

  test.each(recordedFiles.filter((file) => !file.endsWith('.404.json')))(
    '%s matches its endpoint response schema',
    async (file) => {
      const body: unknown = JSON.parse(
        readFileSync(join(dataDir, file), 'utf8'),
      );

      await expect(
        findTbaGetEndpoint(recordedPath(file))?.validateResponse(body),
      ).resolves.toBeDefined();
    },
  );
});
