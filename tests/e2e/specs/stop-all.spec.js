// 全部停止 (#397): the sidebar button, its question, and Cmd+. — with CLIs that never answer by themselves.
const { test, expect, sidebar, botButton, send, fakeMode } = require('../fixtures');

const button = page => sidebar(page).locator('[data-stop-all]');
const question = page => page.locator('#ask-root');

async function twoRunning(page, zook) {
  await expect(button(page)).toHaveCount(0);  // nothing is running
  fakeMode(zook, 'codex', 'hang');
  for (const bot of ['工程師', '研究助手']) { await botButton(page, bot).click(); await send(page, '整理資料'); await expect(page.getByRole('button', { name: '停止回覆' })).toBeVisible(); }
  await expect(button(page)).toBeVisible();
}

test('全部停止：按鈕先問；取消不停，確認後兩則都停、按鈕消失', async ({ page, zook, pageErrors }) => {
  await twoRunning(page, zook);
  await button(page).click();
  await expect(question(page)).toContainText('要停止 2 則回覆嗎？');
  await question(page).getByRole('button', { name: '取消' }).click();
  await expect(question(page)).toBeHidden(); await expect(button(page)).toBeVisible();
  await button(page).click();
  await question(page).getByRole('button', { name: '全部停止' }).click();
  await expect(page.getByText('已停止 2 則回覆。')).toBeVisible();
  await expect(button(page)).toHaveCount(0);
  fakeMode(zook, 'codex', '');
  await send(page, '你好');  // sent after the stop: answered as always
  await expect(page.getByRole('main').getByText('假回覆：收到')).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test('全部停止：⌘. 在輸入框裡也會問；沒有工作時不動作', async ({ page, zook }) => {
  await page.keyboard.press('Meta+.'); await expect(question(page)).toHaveCount(0);
  await twoRunning(page, zook);
  await page.getByRole('textbox', { name: '輸入訊息' }).focus();
  await page.keyboard.press('Meta+.');
  await expect(question(page)).toContainText('要停止 2 則回覆嗎？');
  await question(page).getByRole('button', { name: '全部停止' }).click();
  await expect(button(page)).toHaveCount(0);
});
