import { getTeam, getTeamMediaByYear } from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import team1124 from './mocks/data/team/frc1124.json' with { type: 'json' };

test.describe('/suggest/team/media', () => {
  test('fills the media URL given in the link', async ({ page, mockTba }) => {
    await mockTba(getTeam, { path: { team_key: 'frc1124' } }, team1124);
    await mockTba(
      getTeamMediaByYear,
      { path: { team_key: 'frc1124', year: 2024 } },
      [],
    );
    await gotoHydrated(
      page,
      '/suggest/team/media?team_key=frc1124&year=2024&media_url=https://imgur.com/aF8T5ZE',
    );

    await expect(page.getByRole('textbox', { name: 'Media URL' })).toHaveValue(
      'https://imgur.com/aF8T5ZE',
    );
  });
});
