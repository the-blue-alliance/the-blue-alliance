import { getTeam, getTeamSocialMedia } from '~/api/tba/read';

import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import team1124 from './mocks/data/team/frc1124.json' with { type: 'json' };
import team1124SocialMedia from './mocks/data/team/frc1124/social_media.json' with { type: 'json' };

test.describe('/suggest/team/social_media', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockTba(getTeam, { path: { team_key: 'frc1124' } }, team1124);
    await mockTba(
      getTeamSocialMedia,
      { path: { team_key: 'frc1124' } },
      team1124SocialMedia,
    );
    await gotoHydrated(page, '/suggest/team/social_media?team_key=frc1124');
  });

  test('shows the selected team', async ({ page }) => {
    await expect(page.getByText(/^Team 1124 — /)).toBeVisible();
  });

  test('advertises GitHub accounts', async ({ page }) => {
    await expect(
      page.getByText('GitHub accounts', { exact: true }),
    ).toBeVisible();
  });

  test('shows the existing social media heading', async ({ page }) => {
    await expect(
      page.getByRole('heading', { name: 'Existing social media accounts' }),
    ).toBeVisible();
  });

  test('prompts a signed-out user to sign in', async ({ page }) => {
    await page
      .getByRole('textbox', { name: 'Social media URL' })
      .fill('https://github.com/frc1124');
    await page.getByRole('button', { name: 'Add Social Media' }).click();

    await expect(
      page.getByRole('heading', { name: 'Sign in to suggest social media' }),
    ).toBeVisible();
  });
});

test.describe('/suggest/team/social_media with a pre-filled link', () => {
  test.beforeEach(async ({ mockTba }) => {
    await mockTba(getTeam, { path: { team_key: 'frc1124' } }, team1124);
    await mockTba(
      getTeamSocialMedia,
      { path: { team_key: 'frc1124' } },
      team1124SocialMedia,
    );
  });

  test('fills the social media URL given in the link', async ({ page }) => {
    await gotoHydrated(
      page,
      '/suggest/team/social_media?team_key=frc1124&media_url=https://github.com/frc1124',
    );

    await expect(
      page.getByRole('textbox', { name: 'Social media URL' }),
    ).toHaveValue('https://github.com/frc1124');
  });
});
