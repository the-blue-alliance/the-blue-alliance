import { expect, test } from './fixtures';
import { gotoHydrated } from './helpers';
import { mockPage } from './mocks/pages';

test.use({ tbaStrict: true });

test.describe('/suggest/event/media', () => {
  test.beforeEach(async ({ page, mockTba }) => {
    await mockPage(mockTba, '/suggest/event/media?event_key=2026necmp');
    await gotoHydrated(page, '/suggest/event/media?event_key=2026necmp');
  });

  test('shows the selected event', async ({ page }) => {
    await expect(page.getByText(/^2026 .*New England/).first()).toBeVisible();
  });

  test('advertises YouTube videos', async ({ page }) => {
    await expect(
      page.getByText('YouTube videos', { exact: true }),
    ).toBeVisible();
  });

  test('advertises SmugMug albums', async ({ page }) => {
    await expect(
      page.getByText('SmugMug albums', { exact: true }),
    ).toBeVisible();
  });

  test('shows existing event media', async ({ page }) => {
    await expect(
      page.getByRole('heading', { name: /^Existing Media \(\d+\)$/ }),
    ).toBeVisible();
  });

  test('prompts a signed-out user to sign in', async ({ page }) => {
    await page
      .getByRole('textbox', { name: 'Media URL' })
      .fill('https://www.youtube.com/watch?v=pRaKQ0yCLJY');
    await page.getByRole('button', { name: 'Add Media' }).click();

    await expect(
      page.getByRole('heading', { name: 'Sign in to suggest media' }),
    ).toBeVisible();
  });
});
