import { mkdir, rename, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { format, resolveConfig } from 'prettier';

import { client } from '~/api/tba/read/client.gen';
import type { TbaRequestKey } from '~/test/tbaRequest';

import { recordedFile, recordedStatus } from './recorded';

export async function recordTbaResponses(
  requests: TbaRequestKey[],
): Promise<string[]> {
  if (!process.env.VITE_TBA_API_READ_KEY) {
    process.loadEnvFile(join(import.meta.dirname, '../../.env'));
  }
  const messages: string[] = [];
  for (const { method, path } of requests) {
    if (method !== 'GET' || recordedStatus(path) !== undefined) {
      continue;
    }
    const response = await fetch(`${client.getConfig().baseUrl}${path}`, {
      headers: { 'X-TBA-Auth-Key': process.env.VITE_TBA_API_READ_KEY ?? '' },
    });
    if (!response.ok && response.status !== 404) {
      messages.push(
        `Skipped GET ${path}: production returned ${response.status}`,
      );
      continue;
    }
    const file = recordedFile(path, response.status);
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
