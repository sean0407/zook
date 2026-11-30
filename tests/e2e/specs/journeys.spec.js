// Key user journeys, section 一 of loop/journeys.md (#371). Bot replies come from tests/e2e/fake-cli.
const { test, expect, sidebar, botButton, sidebarNames, send, createBot, openPage } = require('../fixtures');

const header = page => page.getByRole('main').locator('header');

test('J01 第一次打開：看到側欄、輸入框，沒有錯誤訊息', async ({ page, pageErrors }) => {
  await expect(sidebar(page).getByRole('button', { name: '新增 Bot' })).toBeVisible();
  await expect(page.getByRole('textbox', { name: '輸入訊息' })).toBeVisible();
  await expect(page.getByRole('button', { name: '傳送訊息' })).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test('J02 建 Bot：填名稱、人格、工作指示後建立，模型自動配好，側欄出現', async ({ page }) => {
  // Zook first learns which models are signed in (a few seconds after it opens). A Bot made before that stays on 自動選擇:
  // a known gap, reported with #371; here the journey starts once Zook knows.
  await expect.poll(() => page.evaluate(() => fetch('/api/state').then(r => r.json()).then(s => !!s.autoStatus)), { timeout: 30_000 }).toBe(true);
  await createBot(page, { name: '寫程式小幫手', persona: '冷靜直接的資深工程師，先給結論。', instructions: '審查程式碼，只列出會出錯的問題。' });
  await expect(botButton(page, '寫程式小幫手')).toBeVisible();
  const detail = page.getByRole('complementary', { name: '詳情' });
  await expect(detail.getByRole('heading', { name: '寫程式小幫手' })).toBeVisible();
  await expect(detail.getByText(/^(Codex|Claude) · /)).toBeVisible({ timeout: 30_000 });  // matched to a signed-in model, not left on 自動
});

test('J03 編輯 Bot：改名稱和模型後儲存，重開視窗仍是新值', async ({ page }) => {
  await botButton(page, '研究助手').click();
  await page.getByRole('button', { name: '編輯設定' }).click();
  let dialog = page.getByRole('dialog', { name: '編輯 Bot' });
  await dialog.getByRole('textbox', { name: '為 Bot 命名（必填）' }).fill('研究員');
  await dialog.getByRole('combobox', { name: /模型與帳號/ }).selectOption({ label: 'Claude' });
  await dialog.getByRole('button', { name: '儲存' }).click();
  await expect(dialog).toBeHidden();
  await page.reload();
  await botButton(page, '研究員').click();
  await page.getByRole('button', { name: '編輯設定' }).click();
  dialog = page.getByRole('dialog', { name: '編輯 Bot' });
  await expect(dialog.getByRole('textbox', { name: '為 Bot 命名（必填）' })).toHaveValue('研究員');
  await expect(dialog.getByRole('combobox', { name: /模型與帳號/ }).locator('option:checked')).toHaveText('Claude');
});

test('J04 單聊收到回覆，對話留在原位', async ({ page }) => {
  await botButton(page, '工程師').click();
  await send(page, '你好');
  await expect(page.getByRole('main').getByText('假回覆：收到')).toBeVisible();
  await expect(header(page).getByRole('button', { name: /^工程師/ })).toBeVisible();
});

test('J05 切換 Bot：側欄順序不變，右邊換成該 Bot 的對話', async ({ page }) => {
  await send(page, '給管理員的訊息');
  await expect(page.getByRole('main').getByText('假回覆：收到')).toBeVisible();
  const before = await sidebarNames(page);
  await botButton(page, '研究助手').click();
  await expect(header(page).getByRole('button', { name: /^研究助手/ })).toBeVisible();
  await expect(page.getByRole('main').getByText('給管理員的訊息')).toBeHidden();
  await botButton(page, '管理員').click();
  await expect(page.getByRole('main').getByText('給管理員的訊息')).toBeVisible();
  expect(await sidebarNames(page)).toEqual(before);
});

test.fixme('J05 切換 Bot：側欄捲動位置不變（等 PR #144 合併）', async () => {});

test.fixme('J06 新訊息排序：傳訊息後該 Bot 移到分區最上面，釘選的照舊在最上面（等 #368 合併）', async () => {});

test.fixme('J07 多選與批次：Shift 範圍選、Cmd 逐一選，右鍵批次釘選、移至、刪除（等 PR #145 合併）', async () => {});

test('J08 刪除 Bot：確認框寫出名稱、有按鈕；取消留下，確認後消失', async ({ page }) => {
  const ask = page.getByRole('alertdialog');
  const remove = async () => {
    await botButton(page, '研究助手').click();
    await page.getByRole('button', { name: '編輯設定' }).click();
    await page.getByRole('dialog', { name: '編輯 Bot' }).getByRole('button', { name: '刪除 Bot' }).click();
    await expect(ask.getByRole('heading', { name: '刪除「研究助手」？' })).toBeVisible();
    await expect(ask.getByRole('button', { name: '取消' })).toBeVisible();
    await expect(ask.getByRole('button', { name: '刪除' })).toBeVisible();
  };
  await remove();
  await ask.getByRole('button', { name: '取消' }).click();
  await expect(ask).toBeHidden();
  await page.getByRole('dialog', { name: '編輯 Bot' }).getByRole('button', { name: '取消' }).click();
  await expect(botButton(page, '研究助手')).toBeVisible();
  await remove();
  await ask.getByRole('button', { name: '刪除' }).click();
  await expect(botButton(page, '研究助手')).toHaveCount(0);
});

test.fixme('J09 關閉視窗：改過表單後按 X、取消或 Esc 直接關閉，不問要不要放棄（等 #370 合併）', async () => {});

test('J10 建群組並對話：主持人分工，收到成員回覆', async ({ page }) => {
  await sidebar(page).getByRole('button', { name: '新增群組' }).click();
  const dialog = page.getByRole('dialog', { name: '新增群組' });
  await dialog.getByRole('button', { name: '不設主持人' }).click();
  await page.getByRole('option', { name: '管理員' }).click();
  for (const name of ['管理員', '研究助手', '工程師']) await dialog.getByRole('switch', { name }).setChecked(true);
  await dialog.getByRole('button', { name: '建立群組' }).click();
  await expect(dialog).toBeHidden();
  await send(page, '請分工整理資料');
  const main = page.getByRole('main');
  await expect(main.getByText('@研究助手：負責第 1 部分').first()).toBeVisible();
  await expect(main.getByText('研究助手 回覆：完成我的部分')).toBeVisible();
  await expect(main.getByText('工程師 回覆：完成我的部分')).toBeVisible();
});

test('J12 用量頁：每個帳號一張卡片、可調整順序；新增帳號視窗能開能關', async ({ page }) => {
  await openPage(page, '◷ 各模型使用量');
  const main = page.getByRole('main');
  const cards = () => main.getByRole('heading', { level: 3 }).allInnerTexts();
  await expect(main.getByRole('heading', { name: 'Claude', level: 3 })).toBeVisible();
  expect(await cards()).toEqual(['Codex', 'Claude']);
  await main.getByRole('button', { name: /調整 Codex 的順序/ }).focus();  // the keyboard way to drag a card
  await page.keyboard.press('ArrowDown');
  await expect.poll(cards).toEqual(['Claude', 'Codex']);
  await page.reload();
  await expect.poll(cards).toEqual(['Claude', 'Codex']);
  await main.getByRole('button', { name: '＋ 帳號' }).first().click();
  const dialog = page.getByRole('dialog', { name: '新增帳號' });
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', { name: '取消' }).click();
  await expect(dialog).toBeHidden();
});

test('J14 設定頁：每個段落打得開；改一個開關後重新整理，值仍在', async ({ page }) => {
  await page.getByRole('button', { name: '設定', exact: true }).click();
  const main = page.getByRole('main');
  const nav = main.getByRole('navigation', { name: '跳到設定的段落' });
  await expect(main.locator('.loading-block')).toHaveCount(0);  // 遠端連線 shows while it loads, then goes away on a Mac without it
  for (const name of await nav.getByRole('button').allInnerTexts()) {
    await nav.getByRole('button', { name, exact: true }).click();
    await expect(main.getByRole('heading', { name: new RegExp('^(▾ )?' + name + '$'), level: 2 })).toBeInViewport();  // 進階 folds open
  }
  const web = main.getByRole('switch', { name: '上網搜尋' });
  const was = await web.isChecked();
  await web.setChecked(!was);
  await page.reload();
  if (!(await main.getByRole('heading', { name: '設定', level: 1 }).isVisible())) await page.getByRole('button', { name: '設定', exact: true }).click();
  await expect(main.getByRole('switch', { name: '上網搜尋' })).toBeChecked({ checked: !was });
});

test.describe('J17 深色與 800 寬', () => {
  test.use({ colorScheme: 'dark', viewport: { width: 800, height: 700 } });

  async function fits(page, ...locators) {
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);  // nothing cut off at the side
    for (const locator of locators) await expect(locator).toBeInViewport({ ratio: 1 });
  }

  test('J01 深色、窄視窗', async ({ page }) => {
    const dark = await page.evaluate(() => getComputedStyle(document.body).backgroundColor.match(/\d+/g).slice(0, 3).reduce((a, b) => a + +b, 0) < 3 * 128);
    expect(dark).toBe(true);
    await fits(page, page.getByRole('textbox', { name: '輸入訊息' }), page.getByRole('button', { name: '傳送訊息' }));
  });

  test('J02 深色、窄視窗', async ({ page }) => {
    await page.getByRole('button', { name: '新增 Bot' }).first().click();
    const dialog = page.getByRole('dialog', { name: '新增 Bot' });
    await fits(page, dialog.getByRole('button', { name: '建立 Bot' }), dialog.getByRole('button', { name: '取消' }), dialog.getByRole('button', { name: '關閉' }));
    await dialog.getByRole('button', { name: '取消' }).click();
    await createBot(page, { name: '小幫手', persona: '親切的助理。' });
    await expect(botButton(page, '小幫手')).toBeVisible();
  });

  test('J05 深色、窄視窗', async ({ page }) => {
    await send(page, '給管理員的訊息');
    await expect(page.getByRole('main').getByText('假回覆：收到')).toBeVisible();
    await botButton(page, '研究助手').click();
    await expect(header(page).getByRole('button', { name: /^研究助手/ })).toBeVisible();
    await expect(page.getByRole('main').getByText('給管理員的訊息')).toBeHidden();
    await fits(page, page.getByRole('button', { name: '傳送訊息' }));
  });
});

test('E01 模型沒登入：卡片寫「沒登入」，「去登入」捲到該模型的卡片並標出', async ({ page }) => {
  await botButton(page, '工程師').click();
  await send(page, '模擬沒登入');
  const card = page.getByRole('main').locator('.failure-card');
  await expect(card.getByText('沒登入', { exact: true })).toBeVisible();
  await card.getByRole('button', { name: '去登入' }).click();
  const target = page.locator('.usage-card[data-row-key="codex"]');
  await expect(target).toHaveClass(/fresh/);
  await expect(target).toBeInViewport();
});

test('#388 Zook 連線過期：顯示「連線已過期」和重新整理，停止輪詢；重新整理後恢復', async ({ page, zook }) => {
  await page.context().clearCookies();
  await expect(page.getByText('連線已過期')).toBeVisible({ timeout: 10_000 });  // the next poll is refused
  const calls = [];
  page.on('request', r => { if (r.url().includes('/api/')) calls.push(r.url()); });
  await page.waitForTimeout(4000);
  expect(calls).toEqual([]);  // polling stopped
  await page.context().addCookies([{ name: 'swarmr_session', value: zook.token, domain: '127.0.0.1', path: '/' }]);
  await page.getByRole('button', { name: '重新整理' }).click();
  await expect(page.getByRole('textbox', { name: '輸入訊息' })).toBeVisible();
});
