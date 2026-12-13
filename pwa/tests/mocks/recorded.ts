import type { JsonBodyType } from 'msw';
import { existsSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';

export interface RecordedResponse {
  status: number;
  body: JsonBodyType;
}

export function recordedFile(path: string, status: number): string {
  const note = status === 200 ? '' : `.${status}`;
  return join(import.meta.dirname, 'data', `${path}${note}.json`);
}

export function recordedStatus(path: string): number | undefined {
  return [200, 404].find((status) => existsSync(recordedFile(path, status)));
}

export async function readRecordedResponse(
  path: string,
): Promise<RecordedResponse | undefined> {
  const status = recordedStatus(path);
  if (status === undefined) {
    return undefined;
  }
  return {
    status,
    body: JSON.parse(await readFile(recordedFile(path, status), 'utf8')),
  };
}
