import { expect, test } from '@playwright/test';

test.use({ channel: 'msedge' });

const WEB = process.env.WASHKIT_WEB_URL ?? 'http://127.0.0.1:4173';

test('pays with a stored-value card and shows the remaining times', async ({ page }) => {
  await page.goto(WEB);
  await expect(page.getByRole('heading', { name: /WashKit/ })).toBeVisible();
  await page.getByLabel('用户 ID').fill('401');
  await page.getByLabel('支付方式').selectOption('card');
  await page.getByLabel('次卡编号', { exact: true }).fill('1901');
  await page.getByLabel('日期').fill('2027-02-01');
  await page.getByLabel('时段').selectOption('10:00');
  await page.getByRole('button', { name: '预约', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('预约成功（次卡扣次）');

  await page.getByLabel('查询次卡编号').fill('1901');
  await page.getByRole('button', { name: '查询次卡' }).click();
  await expect(page.getByTestId('card-remaining')).toContainText('剩余 4 次');
  await expect(page.getByRole('heading', { name: '次卡查询与退款' })).toBeVisible();
});
