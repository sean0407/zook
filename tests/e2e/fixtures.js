// Each test gets its own Zook backend: a fresh data folder, a free port, and the fake CLIs in fake-cli/ (no real AI CLI is used).
const base = require('@playwright/test');
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');

const REPO = path.resolve(__dirname, '../..');
const FAKE_CLI = path.join(__dirname, 'fake-cli');
const PYTHON = process.env.ZOOK_E2E_PYTHON || '/usr/bin/python3';

// fakeModes: {codex: 'auth', …} written before Zook starts (see fake-cli/). root: start again on the data a stopped Zook left (keep).
async function startZook(fakeModes = {}, root = fs.mkdtempSync(path.join(os.tmpdir(), 'zook-e2e-'))) {
  const home = path.join(root, 'home'); fs.mkdirSync(home, { recursive: true });
  for (const [cli, mode] of Object.entries(fakeModes)) fakeMode({ root }, cli, mode);
  const env = {
    PATH: FAKE_CLI + ':/usr/bin:/bin:/usr/sbin:/sbin',
    HOME: home, TMPDIR: os.tmpdir(), LANG: 'en_US.UTF-8',
    ZOOK_CLI_DIRS: FAKE_CLI,            // only the fake CLIs are found
    ZOOK_SECRETS_DIR: path.join(root, 'secrets'),
    ZOOK_SKIP_UPDATE_CHECK: '1', ZOOK_SHELL_ENV: '0', ZOOK_GMAIL_SKIP_CHECK: '1',
  };
  if (process.env.FAKE_CLI_LOG) env.FAKE_CLI_LOG = process.env.FAKE_CLI_LOG;  // keep the prompts the fake CLIs got
  const proc = spawn(PYTHON, [path.join(REPO, 'backend/server.py'), '--port', '0', '--data-dir', path.join(root, 'data'), '--assets', path.join(REPO, 'frontend')],
    { cwd: REPO, env, stdio: ['ignore', 'pipe', 'pipe'] });
  let stderr = '';
  proc.stderr.on('data', d => { stderr = (stderr + d).slice(-4000); });
  const stop = async (keep = false) => {
    if (proc.exitCode === null && proc.signalCode === null) {
      const done = new Promise(r => proc.once('exit', r));
      process.kill(proc.pid, 'SIGTERM');
      await Promise.race([done, new Promise(r => setTimeout(r, 5000))]);
      if (proc.exitCode === null && proc.signalCode === null) process.kill(proc.pid, 'SIGKILL');
    }
    if (keep) return;
    // only the temporary folder this test made; a CLI the backend started may still be finishing a write
    try { fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch (e) { console.warn('could not remove ' + root + ': ' + e.message); }
  };
  try {
    const first = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Zook did not start in 20 s\n' + stderr)), 20_000);
    readline.createInterface({ input: proc.stdout }).once('line', line => { clearTimeout(timer); resolve(line); });
    proc.once('exit', code => { clearTimeout(timer); reject(new Error('Zook exited with ' + code + '\n' + stderr)); });
  });
    proc.stdout.resume();
    const { port, token } = JSON.parse(first);
    return { url: `http://127.0.0.1:${port}/`, token, root, stop };
  } catch (e) { await stop(); throw e; }  // did not start: nothing left behind
}

// A fake CLI fails from its next run on as mode says ('' answers again): fake-cli/codex and fake-cli/claude (#372).
function fakeMode(zook, cli, mode) {
  const file = path.join(zook.root, 'home', 'fake-' + cli);
  if (mode) fs.writeFileSync(file, mode); else fs.rmSync(file, { force: true });
}

const test = base.test.extend({
  fakeModes: [{}, { option: true }],
  zook: async ({ fakeModes }, use) => {
    const zook = await startZook(fakeModes);
    // Stop Zook, change its saved data with edit(data), and start it again on the same folder (the page has to open the new url).
    const restart = async edit => {
      await handle.stop(true);
      const file = path.join(zook.root, 'data', 'swarmr.json');
      const data = JSON.parse(fs.readFileSync(file, 'utf8')); edit(data); fs.writeFileSync(file, JSON.stringify(data));
      Object.assign(handle, await startZook({}, zook.root));
    };
    const handle = Object.assign({}, zook, { restart });
    try { await use(handle); } finally { await handle.stop(); }
  },
  pageErrors: async ({}, use) => { await use([]); },  // errors on the page from the first load on (J01)
  page: async ({ page, zook, pageErrors }, use) => {
    page.on('pageerror', e => pageErrors.push(e.message));
    page.on('console', m => { if (m.type() === 'error') pageErrors.push(m.text()); });
    await page.context().addCookies([{ name: 'swarmr_session', value: zook.token, domain: '127.0.0.1', path: '/' }]);
    await page.goto(zook.url);
    await base.expect(page.getByRole('textbox', { name: '輸入訊息' })).toBeVisible();
    await use(page);
  },
});

// Shared steps
const sidebar = page => page.locator('aside.sidebar');  // the unnamed complementary region on the left
const botButton = (page, name) => sidebar(page).getByRole('button', { name: new RegExp('^' + name + ' ') });
const sidebarNames = async page => (await sidebar(page).getByRole('button').allInnerTexts()).map(t => t.trim().split('\n')[0]).filter(Boolean);

async function send(page, text) {
  await page.getByRole('textbox', { name: '輸入訊息' }).fill(text);
  await page.getByRole('button', { name: '傳送訊息' }).click();
}

// #374: the 新增 Bot window has a name and a look only; the rest is prepared after 建立.
async function createBot(page, { name, shape = 3 }) {
  await sidebar(page).getByRole('button', { name: '新增 Bot' }).click();
  const dialog = page.getByRole('dialog', { name: '新增 Bot' });
  await dialog.getByRole('textbox', { name: '為 Bot 命名（必填）' }).fill(name);
  await dialog.getByRole('button', { name: '選擇形狀和顏色' }).click();
  await dialog.getByRole('button', { name: '形狀 ' + shape, exact: true }).click();
  await dialog.getByRole('button', { name: '建立 Bot' }).click();
  await base.expect(dialog).toBeHidden();
}

async function openPage(page, item) {
  await page.getByRole('button', { name: '開啟功能選單' }).click();
  await page.getByRole('button', { name: item }).click();
}

module.exports = { test, fakeMode, expect: base.expect, sidebar, botButton, sidebarNames, send, createBot, openPage };
