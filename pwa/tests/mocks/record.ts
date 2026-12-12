import type { JsonBodyType } from 'msw';
import { existsSync } from 'node:fs';
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { format, resolveConfig } from 'prettier';

import { client } from '~/api/tba/read/client.gen';
import type { TbaRequestKey } from '~/test/tbaRequest';

function mockDataFile(path: string): string {
  return join(import.meta.dirname, 'data', `${path}.json`);
}

export async function readRecordedResponse(
  path: string,
): Promise<JsonBodyType | undefined> {
  const file = mockDataFile(path);
  if (existsSync(file)) {
    return JSON.parse(await readFile(file, 'utf8'));
  }
  if (!process.env.TBA_RECORD) {
    throw new Error(
      `No recorded response for ${path}. Save one with TBA_RECORD=1.`,
    );
  }
  return undefined;
}

export async function recordTbaResponses(
  requests: TbaRequestKey[],
): Promise<string[]> {
  if (!process.env.VITE_TBA_API_READ_KEY) {
    process.loadEnvFile(join(import.meta.dirname, '../../.env'));
  }
  const messages: string[] = [];
  for (const { method, path } of requests) {
    const file = mockDataFile(path);
    if (method !== 'GET' || existsSync(file)) {
      continue;
    }
    const response = await fetch(`${client.getConfig().baseUrl}${path}`, {
      headers: { 'X-TBA-Auth-Key': process.env.VITE_TBA_API_READ_KEY ?? '' },
    });
    if (!response.ok) {
      messages.push(
        `Skipped GET ${path}: production returned ${response.status}. Mock it with new TbaStatus(${response.status}).`,
      );
      continue;
    }
    await mkdir(dirname(file), { recursive: true });
    // Parallel workers can record the same response; rename is atomic.
    const tempFile = `${file}.${process.pid}.tmp`;
    await writeFile(
      tempFile,
      await format(JSON.stringify(await response.json()), {
        ...(await resolveConfig(file)),
        filepath: file,
      }),
    );
    await rename(tempFile, file);
    messages.push(`Recorded GET ${path} to ${file}`);
  }
  return messages;
}
