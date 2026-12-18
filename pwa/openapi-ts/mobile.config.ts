import type { UserConfig } from '@hey-api/openapi-ts';
import path from 'path';

export default {
  input: path.resolve(
    __dirname,
    '../../src/backend/web/static/swagger/client_v9.json',
  ),
  output: {
    path: 'app/api/tba/mobile/',
  },
  plugins: ['@hey-api/client-fetch', '@tanstack/react-query'],
} satisfies UserConfig;
