// Key user journeys, section 一 of loop/journeys.md (#371). Bot replies come from tests/e2e/fake-cli.
const { test, expect, sidebar, botButton, sidebarNames, send, createBot, openPage } = require('../fixtures');

const header = page => page.getByRole('main').locator('header');
// The Bot names in one part of the sidebar (已釘選, 團隊, …), top to bottom.
const botsIn = (page, part) => sidebar(page).locator('.side-section', { has: page.getByRole('button', { name: new RegExp('^' + part + ' ') }) })
  .locator('.side-row[data-action="select-bot"]').evaluateAll(rows => rows.map(r => r.querySelector('.side-name').textContent.trim()));
const sideTop = page => sidebar(page).locator('.side-scroll').evaluate(el => el.scrollTop);

test('J01 第一次打開：看到側欄、輸入框，沒有錯誤訊息', async ({ page, pageErrors }) => {
  await expect(sidebar(page).getByRole('button', { name: '新增 Bot' })).toBeVisible();
  await expect(page.getByRole('textbox', { name: '輸入訊息' })).toBeVisible();
  await expect(page.getByRole('button', { name: '傳送訊息' })).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test('J02 建 Bot：只填名字、選頭像就建立，放在「未分區」，準備好後模型自動配好', async ({ page }) => {
  await createBot(page, { name: '寫程式小幫手' });
  const unsorted = sidebar(page).locator('.side-section', { has: page.getByRole('button', { name: /^未分區/ }) });
  await expect(unsorted.getByRole('button', { name: /^寫程式小幫手 / })).toBeVisible();
  const title = header(page).getByRole('button', { name: /^寫程式小幫手/ });
  await expect(title).toContainText('正在準備…');  // the fake CLI takes 2 s to write its persona
  await expect(title).not.toContainText('正在準備…', { timeout: 30_000 });
  const detail = page.getByRole('complementary', { name: '詳情' });
  await expect(detail.getByText(/^(Codex|Claude) · /)).toBeVisible({ timeout: 30_000 });  // matched to a signed-in model, not left on 自動
});

test('J03 編輯 Bot：改名稱和模型後儲存，重開視窗仍是新值', async ({ page }) => {
  await botButton(page, '研究助手').click();
  await page.getByRole('button', { name: '編輯設定' }).click();
  let dialog = page.getByRole('dialog', { name: '編輯 Bot' });
  await dialog.getByRole('textbox', { name: '為 Bot 命名（必填）' }).fill('研究員');
  await dialog.locator('.model-picker .dd-btn').click();  // #391: 家＋型號 in one menu
  await dialog.getByRole('option', { name: 'Claude · 建議的型號' }).click();
  await dialog.getByRole('button', { name: '儲存' }).click();
  await expect(dialog).toBeHidden();
  await page.reload();
  await botButton(page, '研究員').click();
  await page.getByRole('button', { name: '編輯設定' }).click();
  dialog = page.getByRole('dialog', { name: '編輯 Bot' });
  await expect(dialog.getByRole('textbox', { name: '為 Bot 命名（必填）' })).toHaveValue('研究員');
  await expect(dialog.locator('.model-picker .dd-label')).toHaveText('Claude · 建議的型號');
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

test('J05 切換 Bot：側欄捲動位置不變', async ({ page, zook }) => {
  await zook.restart(data => {  // enough Bots for the sidebar to scroll
    for (let i = 1; i <= 30; i++) data.bots.push({ id: 'extra' + i, name: '助手' + i, color: '#14b8a6', shape: 'square', instructions: '', provider: '', model: '', pinned: false, section: '團隊', messages: [] });
  });
  await page.context().addCookies([{ name: 'swarmr_session', value: zook.token, domain: '127.0.0.1', path: '/' }]);
  await page.goto(zook.url);
  await expect(page.getByRole('textbox', { name: '輸入訊息' })).toBeVisible();
  await expect(async () => {  // the sidebar may be drawn again meanwhile (first poll, a greeting): find the row again each try
    await botButton(page, '助手25').scrollIntoViewIfNeeded({ timeout: 2000 });
    expect(await sideTop(page)).toBeGreaterThan(0);
  }).toPass();
  const top = await sideTop(page), order = await botsIn(page, '團隊');
  for (const name of ['助手24', '助手26']) {  // both in view: clicking does not scroll by itself
    await botButton(page, name).click();
    await expect(header(page).getByRole('button', { name: new RegExp('^' + name) })).toBeVisible();
    await expect(page.getByRole('main').getByText('嗨，有事儘管說。')).toBeVisible();  // its greeting arrived and the page was drawn again
    expect(await sideTop(page)).toBe(top);
    expect(await botsIn(page, '團隊')).toEqual(order);
  }
});

test('J06 新訊息排序：傳訊息的 Bot 移到分區最上面，自動問候不算，釘選的照舊在最上面', async ({ page }) => {
  await botButton(page, '工程師').click();
  await expect(page.getByRole('main').getByText('嗨，有事儘管說。')).toBeVisible();
  expect(await botsIn(page, '團隊')).toEqual(['管理員', '研究助手', '工程師']);  // the greeting does not count
  await send(page, '你好');
  await expect(page.getByRole('main').getByText('假回覆：收到')).toBeVisible();
  await expect.poll(() => botsIn(page, '團隊')).toEqual(['工程師', '管理員', '研究助手']);
  await botButton(page, '研究助手').click({ button: 'right' });
  await page.getByRole('menuitem', { name: '釘選' }).click();
  await expect.poll(() => botsIn(page, '已釘選')).toEqual(['研究助手']);
  await botButton(page, '管理員').click();
  await send(page, '你好');
  await expect(page.getByRole('main').getByText('假回覆：收到')).toBeVisible();
  await expect.poll(() => botsIn(page, '團隊')).toEqual(['管理員', '工程師']);
  expect((await sidebarNames(page)).filter(n => ['研究助手', '管理員', '工程師'].includes(n))).toEqual(['研究助手', '管理員', '工程師']);
});

test('J07 多選與批次：Shift 範圍選、Cmd 逐一選，右鍵批次釘選、移至、刪除', async ({ page }) => {
  const picked = async () => (await sidebar(page).locator('.side-row[aria-selected="true"] .side-name').allInnerTexts()).map(t => t.trim());
  const pickTwo = async () => {
    await expect.poll(picked).toEqual([]);  // the last batch action has finished and dropped its picks
    await botButton(page, '管理員').click({ modifiers: ['ControlOrMeta'] });
    await botButton(page, '工程師').click({ modifiers: ['Shift'] });
    await expect.poll(picked).toEqual(['管理員', '研究助手', '工程師']);
    await botButton(page, '研究助手').click({ modifiers: ['ControlOrMeta'] });
    await expect.poll(picked).toEqual(['管理員', '工程師']);
    await botButton(page, '工程師').click({ button: 'right' });
  };
  await pickTwo();
  await page.getByRole('menuitem', { name: '釘選 2 個 Bot' }).click();
  await expect.poll(() => botsIn(page, '已釘選')).toEqual(['管理員', '工程師']);
  await expect.poll(picked).toEqual([]);
  for (const name of ['管理員', '工程師']) await botButton(page, name).click({ modifiers: ['ControlOrMeta'] });  // 已釘選 now: nothing between them
  await expect.poll(picked).toEqual(['管理員', '工程師']);
  await botButton(page, '工程師').click({ button: 'right' });
  await page.getByRole('menuitem', { name: '團隊' }).click();
  await expect.poll(() => botsIn(page, '團隊')).toEqual(['管理員', '研究助手', '工程師']);
  await pickTwo();
  await page.getByRole('menuitem', { name: '刪除 2 個 Bot…' }).click();
  const ask = page.getByRole('alertdialog');
  await expect(ask.getByRole('heading', { name: '刪除 2 個 Bot？' })).toBeVisible();
  await ask.getByRole('button', { name: '刪除' }).click();
  await expect.poll(() => botsIn(page, '團隊')).toEqual(['研究助手']);
});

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

test('J09 關閉視窗：改過表單後按 X、取消或 Esc 直接關閉，不問要不要放棄', async ({ page }) => {
  await botButton(page, '研究助手').click();
  const dialog = page.getByRole('dialog', { name: '編輯 Bot' });
  for (const close of [() => dialog.getByRole('button', { name: '取消' }).click(), () => dialog.getByRole('button', { name: '關閉' }).click(), () => page.keyboard.press('Escape')]) {
    await page.getByRole('button', { name: '編輯設定' }).click();
    await dialog.getByRole('textbox', { name: '為 Bot 命名（必填）' }).fill('改過的名字');
    await close();
    await expect(dialog).toBeHidden();
    await expect(page.getByRole('alertdialog')).toHaveCount(0);
  }
  await expect(botButton(page, '研究助手')).toBeVisible();  // not saved
});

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

test('J10 建立群組或 Bot 後馬上打字：視窗等新畫面好了才關，字不會不見', async ({ page }) => {
  const slow = () => page.route('**/api/state', async route => { await new Promise(r => setTimeout(r, 1500)); await route.continue().catch(() => {}); });
  const box = page.getByRole('textbox', { name: '輸入訊息' });
  await sidebar(page).getByRole('button', { name: '新增群組' }).click();
  const dialog = page.getByRole('dialog', { name: '新增群組' });
  for (const name of ['研究助手', '工程師']) await dialog.getByRole('switch', { name }).setChecked(true);
  await slow();
  await dialog.getByRole('button', { name: '建立群組' }).click();
  await expect(dialog).toBeHidden();
  await expect(box).toHaveAttribute('placeholder', /傳送訊息給群組/, { timeout: 100 });  // already the new group
  await box.fill('先打的字');
  await page.waitForTimeout(2000);
  await expect(box).toHaveValue('先打的字');
  await page.unroute('**/api/state');
  await sidebar(page).getByRole('button', { name: '新增 Bot' }).click();
  const bot = page.getByRole('dialog', { name: '新增 Bot' });
  await bot.getByRole('textbox', { name: '為 Bot 命名（必填）' }).fill('慢慢來');
  await slow();
  await bot.getByRole('button', { name: '建立 Bot' }).click();
  await expect(bot).toBeHidden();
  await expect(box).toHaveAttribute('placeholder', /慢慢來/, { timeout: 100 });
});

test('J12 用量頁：每個帳號一張卡片、可調整順序；新增帳號視窗能開能關', async ({ page }) => {
  await openPage(page, '◷ 各模型使用量');
  const main = page.getByRole('main');
  const cards = () => main.getByRole('heading', { level: 3 }).allInnerTexts();
  await expect(main.getByRole('heading', { name: 'Claude', level: 3 })).toBeVisible();
  expect(await cards()).toEqual(['Codex', 'Claude']);
  const handle = main.getByRole('button', { name: /調整 Codex 的順序/ });
  const saved = page.waitForResponse(r => r.url().includes('/api/settings') && r.request().method() === 'PATCH');  // only a press that moved it saves
  await expect(async () => {  // the keyboard way to drag a card; a redraw may take the focus away: press again on the new handle
    // first the page holds still: the same handle stays for half a second, not drawn again (ArrowDown on the last card does nothing, so a second press is safe)
    await expect.poll(() => handle.evaluate(el => { const seen = !!el.zkSeen; el.zkSeen = true; return seen; }), { intervals: [500], timeout: 5000 }).toBe(true);
    await handle.focus();
    await expect(handle).toBeFocused({ timeout: 1000 });
    await page.keyboard.press('ArrowDown');
    await expect.poll(cards, { timeout: 2000 }).toEqual(['Claude', 'Codex']);
  }).toPass({ timeout: 30000 });
  await saved;  // the new order is stored before the page is read again
  await page.reload();
  await expect.poll(cards).toEqual(['Claude', 'Codex']);
  await main.getByRole('button', { name: '＋ 帳號' }).first().click();
  const dialog = page.getByRole('dialog', { name: '新增帳號' });
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', { name: '取消' }).click();
  await expect(dialog).toBeHidden();
});

test('J14 設定頁：五個分頁打得開；改一個開關後重新整理，值仍在', async ({ page }) => {
  await page.getByRole('button', { name: '設定', exact: true }).click();
  const main = page.getByRole('main');
  const tabs = main.getByRole('tablist', { name: '設定分頁' });
  expect(await tabs.getByRole('tab').allInnerTexts()).toEqual(['一般', '個人化', '模型', '裝置', '資料控管']);
  for (const name of ['個人化', '模型', '裝置', '資料控管', '一般']) {
    await tabs.getByRole('tab', { name, exact: true }).click();
    await expect(tabs.getByRole('tab', { name, exact: true })).toHaveAttribute('aria-selected', 'true');
    await expect(main.getByRole('tabpanel')).toBeVisible();
  }
  await tabs.getByRole('tab', { name: '個人化', exact: true }).click();
  const web = main.getByRole('switch', { name: '上網' });
  const was = await web.isChecked();
  const saved = page.waitForResponse(r => r.url().includes('/api/settings') && r.request().method() === 'PATCH');
  await web.setChecked(!was);
  await saved;
  await page.reload();  // the address keeps the tab (#settings/personal)
  await expect(main.getByRole('switch', { name: '上網' })).toBeChecked({ checked: !was });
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
    await createBot(page, { name: '小幫手' });
    await expect(botButton(page, '小幫手')).toBeVisible();
    await fits(page, header(page).getByRole('button', { name: /^小幫手/ }));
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
