import { expect, test } from '@playwright/test';

test.use({ channel: 'msedge' });

const WEB = process.env.WASHKIT_WEB_URL ?? 'http://127.0.0.1:4173';

test('initial workspace shows stores, quote and reservation table', async ({ page }) => {
  await page.goto(WEB);
  await expect(page.getByRole('heading', { name: /WashKit/ })).toBeVisible();
  await expect(page.getByLabel('门店')).toBeVisible();
  await expect(page.getByLabel('车型')).toBeVisible();
  await expect(page.getByTestId('price')).toContainText('¥35.00');
  await expect(page.getByText('我的预约')).toBeVisible();
});
