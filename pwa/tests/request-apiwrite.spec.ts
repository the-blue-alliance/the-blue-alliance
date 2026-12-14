import { getStatus } from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import status from './mocks/data/status.json' with { type: 'json' };

test.describe('/request/apiwrite', () => {
  test('prompts a signed-out user to sign in', async ({ page, mockTba }) => {
    await mockTba(getStatus, {}, status);
    await gotoHydrated(page, '/request/apiwrite');

    await expect(
      page.getByRole('heading', { name: 'Please log in to your TBA Account' }),
    ).toBeVisible();
  });
});
