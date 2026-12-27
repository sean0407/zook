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
    fs.mkdirSync(path.join(zook.root, 'secrets', crypto.createHash('sha256').update('d'.repeat(32) + '/0').digest('hex').slice(0, 32)), { recursive: true });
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
