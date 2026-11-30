// Error journeys E01–E05 of loop/journeys.md (#372). The fake CLIs fail on purpose (fakeMode, fake-cli/); each test checks the card's
// reason, that its next step and button lead to the right place, and that Zook is not left stuck: the next message is answered.
const { test, expect, botButton, send, fakeMode } = require('../fixtures');

const card = page => page.locator('.failure-card');
const reply = page => page.getByRole('main').getByText('假回覆：收到');
const patch = (page, url, body) => page.evaluate(([u, b]) => fetch('/api/' + u, {method: 'PATCH', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}).then(r => r.json()), [url, body]);
const botId = (page, name) => page.evaluate(n => fetch('/api/state').then(r => r.json()).then(s => s.bots.find(b => b.name === n).id), name);

async function failOnce(page, zook, cli, mode) {
  fakeMode(zook, cli, mode);
  await botButton(page, '工程師').click();
  await send(page, '你好');
  await expect(card(page)).toBeVisible();
}

async function answersAgain(page, zook, cli) {
  fakeMode(zook, cli, '');
  const replies = page.getByRole('main').getByText(/^假回覆：收到/), before = await replies.count();
  await send(page, '再試一次');
  await expect(replies).toHaveCount(before + 1);
  await expect(page.locator('.wait-line')).toHaveCount(0);
}

test('E01 模型沒登入：卡片寫沒登入，「去登入」捲到該模型的卡片並標出，之後還能再傳', async ({ page, zook }) => {
  await failOnce(page, zook, 'codex', 'auth');
  await expect(card(page).locator('.pill')).toHaveText('沒登入');
  await expect(card(page)).toContainText('Codex 尚未登入');
  await card(page).getByRole('button', { name: '去登入' }).click();
  await expect(page.getByRole('heading', { name: '各模型使用量' })).toBeVisible();
  const target = page.locator('.usage-card[data-row-key="codex"]');  // #388: scrolled to and marked for a moment
  await expect(target).toHaveClass(/fresh/);
  await expect(target).toBeInViewport();
  await target.getByRole('button', { name: '詳細' }).click();
  await expect(page.locator('[data-action="account-login"][data-id="codex"]').first()).toBeVisible();  // that model's own sign-in
  await page.keyboard.press('Escape');
  await expect(page.locator('.modal-overlay')).toHaveCount(0);
  await botButton(page, '工程師').click();
  await answersAgain(page, zook, 'codex');
});

test.describe('E02 額度用完', () => {
  const onClaude = async (page, fallbacks) => patch(page, 'bots/' + await botId(page, '工程師'), { provider: 'claude', fallbacks });

  test('沒有備用：卡片寫額度用完和恢復時間，「查看額度」到各模型使用量，之後還能再傳', async ({ page, zook }) => {
    await onClaude(page, []);
    await failOnce(page, zook, 'claude', 'quota');
    await expect(card(page).locator('.pill')).toHaveText('額度用完');
    await expect(card(page)).toContainText(/額度約 .*\d\d:\d\d 恢復/);  // the fake's limit resets in two hours
    await card(page).getByRole('button', { name: '查看額度' }).click();
    await expect(page.getByRole('heading', { name: '各模型使用量' })).toBeVisible();
    await botButton(page, '工程師').click();
    await answersAgain(page, zook, 'claude');
  });

  test('有備用：改用備用的訂閱帳號回答，並說明原因', async ({ page, zook }) => {
    await onClaude(page, ['codex']);
    fakeMode(zook, 'claude', 'quota');
    await botButton(page, '工程師').click();
    await send(page, '你好');
    await expect(reply(page)).toBeVisible();
    await expect(page.getByRole('main').getByText('這次改用 Codex')).toBeVisible();
    await expect(card(page)).toHaveCount(0);
  });

  test.describe('備用是 API 計費', () => {
    test.use({ fakeModes: { codex: 'api' } });
    test('不換過去，卡片說明備用沒有改用', async ({ page, zook }) => {
      await onClaude(page, ['codex']);
      await failOnce(page, zook, 'claude', 'quota');
      await expect(card(page)).toContainText('API 計費的帳號不會自動換上');
      await expect(reply(page)).toHaveCount(0);
    });
  });
});

test('E03 連接器授權失效：不當成沒登入，「去連接器」到連接器頁，關閉它再重試會回答', async ({ page, zook }) => {
  // Since Zook 0.13 a refused connector is left out and the reply goes on; a failed reply naming one is left from an older Zook.
  // That reply is made here: a failure, then its saved error replaced with the sentence those versions wrote.
  await patch(page, 'settings', { sharedMcp: ['builtin:gmail'] });
  await failOnce(page, zook, 'codex', 'auth');
  fakeMode(zook, 'codex', '');
  await zook.restart(data => {
    const job = data.jobs.find(j => j.status === 'failed');
    job.error = '連接器「Gmail」的授權被拒絕。請到連接器頁重新登入或更新金鑰，或先關閉這個連接器。'; delete job.errorKind;
  });
  await page.context().addCookies([{ name: 'swarmr_session', value: zook.token, domain: '127.0.0.1', path: '/' }]);
  await page.goto(zook.url);
  await botButton(page, '工程師').click();
  await expect(card(page).locator('.pill')).toHaveText('連接器失效');
  await expect(card(page)).toContainText('到連接器頁重新連接「Gmail」');
  await expect(card(page).getByRole('button', { name: '去登入' })).toHaveCount(0);
  await card(page).getByRole('button', { name: '去連接器' }).click();
  await expect(page.getByRole('heading', { name: /連接器/ }).first()).toBeVisible();
  await expect(page.getByRole('main').getByText('Gmail', { exact: true }).first()).toBeVisible();
  await botButton(page, '工程師').click();
  await card(page).getByRole('button', { name: '關閉這個連接器再重試' }).click();
  await expect(reply(page)).toBeVisible();
  expect((await page.evaluate(() => fetch('/api/state').then(r => r.json()))).settings.sharedMcp).toEqual([]);
});

test('E04 CLI 中途結束：卡片寫白話原因、可以直接重試；重試會回答，不留下進行中的狀態', async ({ page, zook }) => {
  await failOnce(page, zook, 'codex', 'crash');
  await expect(card(page)).toContainText('Codex 沒有完成這次回覆');
  await expect(card(page)).toContainText('可以直接重試');
  await expect(page.locator('.wait-line')).toHaveCount(0);
  fakeMode(zook, 'codex', '');
  await card(page).getByRole('button', { name: '重試' }).click();
  await expect(reply(page)).toBeVisible();
  await answersAgain(page, zook, 'codex');
});

test('E05 CLI 太久沒回應：顯示正在做什麼、可以停止，停止後能再傳', async ({ page, zook }) => {
  fakeMode(zook, 'codex', 'hang');
  await botButton(page, '工程師').click();
  await send(page, '你好');
  await expect(page.locator('.wait-line')).toContainText('執行 1 個指令');
  await page.getByRole('button', { name: '停止回覆' }).click();
  await expect(page.locator('.wait-line')).toHaveCount(0);
  await answersAgain(page, zook, 'codex');
});
