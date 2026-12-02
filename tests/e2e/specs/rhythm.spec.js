// 工作節奏 (PR #172): the running bubble and the latest real steps under it.
const { test, expect, sidebar, botButton, send, fakeMode } = require('../fixtures');

const bubble = page => page.locator('.message.assistant .bubble').last();
const steps = page => page.locator('.wait-recent').last().locator('div');
const fits = page => page.evaluate(() => { const c = document.querySelector('#conversation'); return c.scrollWidth <= c.clientWidth && [...document.querySelectorAll('.wait-recent')].every(e => e.getBoundingClientRect().right <= c.getBoundingClientRect().right); });
const shot = (page, name) => process.env.ZOOK_SHOTS ? page.screenshot({ path: process.env.ZOOK_SHOTS + '/' + name + '.png' }) : null;

async function shown(page) {
  await expect(bubble(page)).toContainText('剛剛：修改檔案');
  await expect(steps(page)).toHaveCount(3);
  await expect(steps(page).nth(1)).toHaveText('修改檔案「b.md」'); await expect(steps(page).nth(2)).toHaveText('修改檔案「a.md」');  // newest first
}

test('工作節奏：單聊顯示真實步驟，長檔名不撐寬', async ({ page, zook }) => {
  fakeMode(zook, 'codex', 'steps');
  await botButton(page, '工程師').click(); await send(page, '整理');
  await shown(page); expect(await fits(page)).toBe(true); await shot(page, 'rhythm');
  await page.setViewportSize({ width: 800, height: 700 }); await expect.poll(() => fits(page)).toBe(true); await shot(page, 'rhythm-800');
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole('button', { name: '停止回覆' }).click();
  await expect(page.locator('.wait-recent')).toHaveCount(0);
});

test('工作節奏：換備用模型時顯示備用的步驟', async ({ page, zook }) => {
  fakeMode(zook, 'codex', 'steps'); fakeMode(zook, 'claude', 'quota');
  await page.evaluate(async () => {
    const bot = (await (await fetch('/api/state')).json()).bots.find(b => b.name === '工程師');
    await fetch('/api/bots/' + bot.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ provider: 'claude', fallbacks: ['codex'] }) });
  });
  await page.reload(); await botButton(page, '工程師').click(); await send(page, '整理');
  await shown(page);
});

test('工作節奏：群組成員也顯示步驟，「全部停止」停掉群組', async ({ page, zook }) => {
  await sidebar(page).getByRole('button', { name: '新增群組' }).click();
  const dialog = page.getByRole('dialog', { name: '新增群組' });
  for (const name of ['研究助手', '工程師']) await dialog.getByRole('switch', { name }).setChecked(true);
  await dialog.getByRole('button', { name: '建立群組' }).click();
  await expect(dialog).toBeHidden();
  fakeMode(zook, 'codex', 'steps'); await send(page, '請分工整理');
  await shown(page); expect(await fits(page)).toBe(true); await shot(page, 'rhythm-group');
  await sidebar(page).locator('[data-stop-all]').click();
  await expect(page.locator('#ask-root')).toContainText('要停止 1 個群組討論嗎？');
  await page.locator('#ask-root').getByRole('button', { name: '全部停止' }).click();
  await expect(page.getByText('已停止 1 個群組討論。')).toBeVisible();
  await expect(page.locator('.wait-recent')).toHaveCount(0);
});
