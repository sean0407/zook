// Phone widths: long names on the connector page, a model's details and the edit windows push nothing off the side.
const { test, expect } = require('../fixtures');
const crypto = require('crypto'), fs = require('fs'), path = require('path');

const NAME = '公司內部非常長名稱的行銷資料連接器正式環境台灣區第二組 Enterprise-Marketing-Data-Warehouse-Connector';  // 80 at most
const NAMES = [NAME.slice(0, 80), 'EnterpriseMarketingDataWarehouseConnectorProductionTaiwanRegionNumberTwoBackup00', '短名稱'];
const shot = (page, name) => process.env.ZOOK_SHOTS ? page.screenshot({ path: process.env.ZOOK_SHOTS + '/' + name + '.png' }) : null;
const see = row => expect(() => row.scrollIntoViewIfNeeded({ timeout: 2000 })).toPass();  // the page may be drawn again meanwhile
// What reaches past the right side, what scrolls sideways, and names squeezed until they read downwards.
const wrong = page => page.evaluate(() => {
  const root = [...document.querySelectorAll('.modal')].pop() || document.querySelector('.page'), seen = [...root.querySelectorAll('*')].filter(e => e.getClientRects().length);
  const what = e => e.tagName + '.' + e.className + ' ' + (e.textContent || '').trim().slice(0, 12);
  return [document.documentElement, root, ...seen].filter(e => e.scrollWidth > e.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(e).overflowX)).map(e => 'scrolls: ' + what(e))
    .concat(seen.filter(e => e.matches('button, input, textarea, h2, h3') && e.getBoundingClientRect().right > innerWidth + 0.5).map(e => 'past the side: ' + what(e)))
    .concat(seen.filter(e => e.matches('.dir-title h3, .modal h2') && e.getBoundingClientRect().width < 60).map(e => 'squeezed: ' + what(e)));
});

for (const width of [320, 375]) test(`手機寬度 ${width}：很長的連接器與 CLI 名稱不把按鈕擠出畫面`, async ({ page, zook }) => {
  const key = '【已存金鑰1】', base = { transport: 'stdio', command: '/usr/bin/true --api-key ' + key, url: '', env: {}, secretName: '', secretId: '', headers: {}, moreSecrets: {}, origin: '', private: 'a'.repeat(32) };
  await zook.restart(data => {
    data.connectors = NAMES.flatMap((name, i) => [{ ...base, id: 'key' + i, name }, { ...base, id: 'web' + i, name, transport: 'http', command: '', url: 'https://127.0.0.1:9/mcp', private: '', oauth: { secretId: 'b'.repeat(32), url: 'https://127.0.0.1:9/mcp', resource: '', name: '帳號 1' } }]);
    data.connectors.push({ ...base, id: 'later', name: NAMES[1], private: 'd'.repeat(32) });  // its key is there and cannot be read
    const unread = id => fs.mkdirSync(path.join(zook.root, 'secrets', id), { recursive: true }), part = id => crypto.createHash('sha256').update(id + '/0').digest('hex').slice(0, 32);
    unread(part('d'.repeat(32))); unread(part('e'.repeat(32))); unread('f'.repeat(32));
    Object.assign(data.settings, { google: { secretId: 'e'.repeat(32), clientId: 'client', tokenEndpoint: 'http://127.0.0.1:9/token', email: 'a.very.long.name.for.marketing.taiwan@enterprise-company.example.com', name: 'a.very.long.name.for.marketing.taiwan@enterprise-company.example.com' }, gmail: { address: 'me@example.com', secretId: 'f'.repeat(32) } });
    data.customProviders = [{ id: 'custom-long', name: NAMES[0], command: '/bin/echo', args: '-p {prompt} --api-key ' + key, model_args: '', models: ['big'], install: '', login: '', status: '', private: 'c'.repeat(32) }];
  });
  await page.setViewportSize({ width, height: 700 });
  await page.context().addCookies([{ name: 'swarmr_session', value: zook.token, domain: '127.0.0.1', path: '/' }]);
  await page.goto(zook.url + '#mcp');
  const paste = page.locator('.dir-title [data-action="connector-edit"]');  // 貼上金鑰
  await expect(paste).toHaveCount(3); await see(paste.first()); await shot(page, `connectors-${width}`);
  expect(await wrong(page)).toEqual([]);
  await see(page.locator('[data-card="zook:web2"]')); await shot(page, `connectors-more-${width}`);
  const later = page.locator('[data-card="zook:later"]'); await see(later); await expect(later).toContainText('暫時讀不到金鑰，不用重新貼。'); await shot(page, `connector-later-${width}`);
  for (const name of ['google', 'gmail']) {  // signed in, only not readable now
    const card = page.locator(`[data-action="${name}-setup"]`).locator('xpath=ancestor::article'); await see(card); await expect(card).toContainText('暫時讀不到金鑰，不用重新貼。'); await expect(card).not.toContainText('尚未'); await shot(page, `${name}-later-${width}`);
  }
  expect(await wrong(page)).toEqual([]);
  await paste.first().click(); await expect(page.getByRole('dialog')).toBeVisible(); await shot(page, `connector-edit-${width}`);
  expect(await wrong(page)).toEqual([]);
  const save = page.getByRole('dialog').getByRole('button', { name: '儲存' }); await expect(save).toBeInViewport({ ratio: 1 });
  await page.locator('.modal-body').last().evaluate(e => { e.scrollTop = e.scrollHeight; }); await shot(page, `connector-edit-end-${width}`);
  await page.goto(zook.url + '?again=1#usage');
  await page.locator('[data-action="account-detail"][data-id="custom-long"]').click(); await expect(page.getByRole('dialog')).toContainText('請重新設定金鑰'); await shot(page, `cli-detail-${width}`);
  expect(await wrong(page)).toEqual([]);
  await page.getByRole('dialog').getByRole('button', { name: '編輯設定' }).click(); await expect(page.getByRole('dialog').getByText('回覆用的參數')).toBeVisible(); await shot(page, `cli-edit-${width}`);
  expect(await wrong(page)).toEqual([]);
});

// The usage page as a list: eight columns do not fit a narrow window, so each account becomes a block of its own there.
for (const width of [320, 375, 700, 920, 921, 1024]) test(`用量列表 ${width}：不超出右邊，也沒有欄位被擠扁`, async ({ page, zook }) => {
  const LONG = 'a.very.long.name.for.marketing.taiwan@enterprise-company.example.com', now = new Date().toISOString();
  const w = (label, usedPercent) => ({ label, usedPercent, resetsAt: Date.now() / 1000 + 7200 }), quota = (...windows) => ({ windows, updatedAt: now });
  const signedIn = { installed: true, canInstall: true, canUpdate: true, status: 'logged_in' };
  const ids = [...Array(12).keys()].map(i => 'p' + i);
  await page.route('**/api/accounts', route => route.fulfill({ json: { providers: [
    { ...signedIn, id: 'codex', name: 'Codex（OpenAI）', email: LONG, version: { current: '0.180.0', latest: '0.180.0', updateAvailable: false }, install: { state: 'succeeded', kind: 'update', was: '0.179.0', log: [] },
      profiles: ids.map((id, i) => ({ id, name: i % 2 ? LONG : '行銷部門台灣區第二組共用帳號正式環境備援用', type: 'login', status: i % 4 === 3 ? 'not_logged_in' : 'logged_in' })) },
    { ...signedIn, id: 'antigravity', name: 'Antigravity', email: LONG, version: { current: '1.9.0', latest: '1.10.0', updateAvailable: true }, profiles: [] },
    { ...signedIn, id: 'claude', name: 'Claude（Anthropic）', email: LONG, install: { state: 'running', kind: 'update', log: [], progress: { received: 184e6, elapsed: 575 } }, profiles: [] }] } }));
  await page.route('**/api/quota*', route => route.fulfill({ json: { providers: [
    { id: 'codex', autoOn: true, quota: quota(w('5 小時', 100), w('每週', 52)), profiles: ids.map((id, i) => ({ id, autoOn: true, quota: i % 3 ? quota(w('5 小時', 4), w('每週', 88)) : quota(w('每週', 100)) })) },
    { id: 'antigravity', autoOn: true, quota: quota(w('Claude 與 GPT 模型 · 每週', 85), w('Gemini 模型 · 5 小時', 10)), profiles: [] }, { id: 'claude', profiles: [] }] } }));
  await page.addInitScript(() => localStorage.setItem('zook-usage-view', 'list'));
  await page.setViewportSize({ width, height: 700 });
  await page.goto(zook.url + '?again=1#usage');
  const rows = page.locator('.usage-list .ul-row[data-row-key]'); await expect(rows).toHaveCount(15); await expect(page.locator('.usage-list .quota-track').first()).toBeVisible();
  await shot(page, `usage-list-${width}`);
  await expect(rows.first()).toContainText('✓ 已更新'); await expect(rows.last()).toContainText('已下載約 184 MB・已過 9 分 35 秒');
  const bad = () => page.evaluate(() => {
    const list = document.querySelector('.usage-list'), edge = Math.min(innerWidth, list.getBoundingClientRect().right) + 0.5, what = e => e.className + ' ' + e.textContent.trim().slice(0, 12);
    const seen = [...list.querySelectorAll('*')].filter(e => e.getClientRects().length && !e.closest('.bar-tip, .ul-head'));
    const wide = []; for (let e = list.parentElement; e; e = e.parentElement) if (e.scrollWidth > e.clientWidth + 1) wide.push('wider than the window: ' + e.tagName + '.' + e.className);
    const over = (a, b) => a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5;
    return wide.concat(seen.filter(e => e.getBoundingClientRect().right > edge).map(e => 'past the side: ' + what(e)))
      .concat([...list.querySelectorAll('.quota-label > span')].filter(e => e.getBoundingClientRect().right > e.closest('.quota-row').getBoundingClientRect().right + 0.5).map(e => 'over the next column: ' + what(e)))
      .concat([...list.querySelectorAll('.quota-label > span')].filter(e => e.getBoundingClientRect().height > 40).map(e => 'reads downwards: ' + what(e)))
      .concat([...list.querySelectorAll('.ul-cell .quota-row')].filter(e => e.getBoundingClientRect().width < 70).map(e => 'squeezed: ' + what(e)))
      .concat([...list.querySelectorAll('.ul-row[data-row-key]')].flatMap(r => { const c = [...r.children].filter(e => e.getClientRects().length && e.textContent.trim()); return c.flatMap((a, i) => c.slice(i + 1).filter(b => over(a.getBoundingClientRect(), b.getBoundingClientRect())).map(b => 'on top of each other: ' + what(a) + ' / ' + what(b))); }));
  });
  expect(await bad()).toEqual([]);
  const said = await rows.first().locator('.quota-label > span:first-child').evaluateAll(els => els.map(e => getComputedStyle(e, '::before').content));
  if (width <= 920) expect(said).toEqual(['"5 小時 "', '"每週 "']); else { expect(said).toEqual(['none', 'none']); await expect(page.locator('.ul-head')).toBeVisible(); }  // which limit each bar is
  const bars = page.locator('.usage-list .quota-row');
  for (const i of [0, 1]) { await bars.nth(i).focus(); await expect(bars.nth(i).locator('.bar-tip')).toBeVisible(); const b = await bars.nth(i).locator('.bar-tip').boundingBox(); expect(b.x).toBeGreaterThanOrEqual(0); expect(b.x + b.width).toBeLessThanOrEqual(width + 0.5); expect(await bad()).toEqual([]); }
  await see(rows.last()); await expect(rows.last().getByRole('button', { name: '詳細' })).toBeInViewport({ ratio: 1 }); await shot(page, `usage-list-end-${width}`);
});

for (const width of [320, 375, 1024]) test(`更新中的卡片 ${width}：看得到下載了多少、過了多久`, async ({ page, zook }) => {
  const log = ['==> Downloading Codex CLI', 'https://example.com/' + 'a-very-long-path/'.repeat(12)];
  await page.route('**/api/accounts', route => route.fulfill({ json: { providers: [
    { id: 'codex', name: 'Codex（OpenAI）', installed: true, canInstall: true, canUpdate: true, status: 'logged_in', email: 'a@example.com', profiles: [], install: { state: 'running', kind: 'update', log, progress: { received: 184e6, elapsed: 575 } } }] } }));
  await page.setViewportSize({ width, height: 700 });
  await page.goto(zook.url + '?again=1#usage');
  const flow = page.locator('.usage-card .login-flow'); await see(flow); await expect(flow).toContainText('已下載約 184 MB・已過 9 分 35 秒'); await expect(flow).toContainText('可能會下載兩次');
  await see(flow.getByRole('button', { name: '取消' })); await shot(page, `updating-${width}`); expect(await wrong(page)).toEqual([]);
});

test('更新中數字一直變，開著的選單和選取的文字都還在', async ({ page, zook }) => {
  let elapsed = 1;
  await page.route('**/api/accounts', route => route.fulfill({ json: { providers: [
    { id: 'codex', name: 'Codex（OpenAI）', installed: true, canInstall: true, canUpdate: true, status: 'logged_in', email: 'a@example.com', profiles: [], install: { state: 'running', kind: 'update', log: ['==> Downloading Codex CLI'], progress: { received: 1e6 * elapsed, elapsed: elapsed++ } } }] } }));
  const checked = page.waitForResponse(r => new URL(r.url()).pathname === '/api/update');  // Zook looks for its own update a few seconds in, and draws the page once more then
  await page.goto(zook.url + '?again=1#usage');
  const words = page.locator('.usage-card [data-download="codex"]'); await expect(words).toContainText('已下載約'); await checked; await page.waitForTimeout(500);
  await page.evaluate(() => { getSelection().selectAllChildren(document.querySelector('.flow-log')); });
  const next = async () => { const old = await words.textContent(); await expect(words).not.toHaveText(old); };
  await next(); await next(); expect(await page.evaluate(() => getSelection().toString())).toContain('Downloading Codex CLI');
  const menu = page.locator('.page .dd').first(); await menu.locator('button').first().click(); await expect(page.locator('.dd.open')).toHaveCount(1);
  await next(); await next(); await expect(page.locator('.dd.open')).toHaveCount(1);
});

test('全部更新進行中，開著的選單不會自己關掉；做完才說結果', async ({ page, zook }) => {
  let n = 0, state = '';
  await page.route('**/api/accounts', route => route.fulfill({ json: { providers: [{ id: 'codex', name: 'Codex（OpenAI）', installed: true, canInstall: true, canUpdate: true, status: 'logged_in', email: 'a@example.com', profiles: [],
    version: state === 'succeeded' ? { current: '0.181.0', latest: '0.181.0', updateAvailable: false } : { current: '0.180.0', latest: '0.181.0', updateAvailable: true },
    install: state ? { state, kind: 'update', was: '0.180.0', log: [], progress: { received: 1e6 * ++n, elapsed: n } } : null }] } }));
  await page.route('**/api/accounts/codex/install', route => { state = 'running'; return route.fulfill({ status: 202, json: { state } }); });
  const checked = page.waitForResponse(r => new URL(r.url()).pathname === '/api/update');
  await page.goto(zook.url + '?again=1#usage'); await checked; await page.waitForTimeout(500);
  await page.locator('[data-action="update-all"]').click(); await page.getByRole('alertdialog').getByRole('button', { name: '更新', exact: true }).click();
  const words = page.locator('.usage-card [data-download="codex"]'); await expect(words).toContainText('已下載約'); await page.waitForTimeout(1000);
  await page.locator('.page .dd').first().locator('button').first().click(); await expect(page.locator('.dd.open')).toHaveCount(1);
  for (let i = 0; i < 3; i++) { const old = await words.textContent(); await expect(words).not.toHaveText(old); }
  await expect(page.locator('.dd.open')).toHaveCount(1); await expect(page.getByText('沒有更新成功')).toHaveCount(0);
  await page.keyboard.press('Escape'); state = 'succeeded'; await expect(page.getByText('Codex 已更新到 0.181.0')).toBeVisible();
});
