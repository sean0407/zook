  // 設定 (#364, 2026-11-30): five tabs like Grok's (一般、個人化、模型、裝置、資料控管). Each tab has its own address (#settings/model …),
  // so reloading stays there. 主動性、存取範圍、對話的開關、手機自動失效、語音語言 and 自動檢查更新 are fixed and not shown (upkeep.py).
  const SETTINGS_TABS = [['general', '一般'], ['personal', '個人化'], ['model', '模型'], ['device', '裝置'], ['data', '資料控管']];
  const settingsTab = () => SETTINGS_TABS.some(([id]) => id === state.settingsTab) ? state.settingsTab : 'general';
  // A fold for what is set once and then left alone; it stays as left while the page is drawn again.
  const settingsFold = (key, html) => `<details class="settings-adv" data-fold="${key}" ${state.folds[key] ? 'open' : ''}><summary><h3 class="settings-h">進階</h3></summary>${html}</details>`;
  function settingsPage() {
    const tab = settingsTab();
    const nav = `<nav class="settings-nav" role="tablist" aria-label="設定分頁">${SETTINGS_TABS.map(([id, name]) => `<button type="button" role="tab" class="nav-chip ${id === tab ? 'active' : ''}" aria-selected="${id === tab}" data-settings-tab="${id}">${name}</button>`).join('')}</nav>`;
    const body = {general: generalTab, personal: personalTab, model: () => modelSection(state.data.settings || {}), device: deviceTab, data: dataTab}[tab]();
    return nav + `<div class="settings-body" role="tabpanel">${body}</div>`;
  }
  document.addEventListener('click', e => {
    const b = e.target.closest?.('[data-settings-tab]');
    if (!b) return;
    state.settingsTab = b.dataset.settingsTab; render();
    $('.page')?.scrollTo?.(0, 0);
    document.querySelector(`[data-settings-tab="${settingsTab()}"]`)?.focus({preventScroll: true});
  });

  // 一般: 深淺色、字體大小、通知 (Mac 的排程通知和手機通知合成一個選單) and the version.
  const NOTICE_LEVELS = [{id: 'all', name: '全部', hint: '完成、失敗、等你核准或回答'}, {id: 'action', name: '只有要我處理的', hint: '手機只在等你核准或回答時通知'}, {id: 'off', name: '關閉'}];
  const PHONE_KEYS = ['done', 'failed', 'approval', 'question'];
  function noticeLevel(s) {
    const on = key => (s.phoneNotify || {})[key] !== false;
    if (s.scheduleNotify === false && !PHONE_KEYS.some(on)) return 'off';
    return !on('done') && !on('failed') ? 'action' : 'all';
  }
  const noticeBody = level => ({scheduleNotify: level !== 'off', phoneNotify: Object.fromEntries(PHONE_KEYS.map(k => [k, level === 'all' || (level === 'action' && ['approval', 'question'].includes(k))]))});
  function generalTab() {
    const s = state.data.settings, u = state.update || {};
    const status = u.state === 'checking' ? '正在檢查…' : u.available ? `有新版 ${esc(u.latest)}` : u.error ? esc(u.error) : u.latest ? '已是最新版' : '尚未檢查';
    return `<div class="setting-list">${settingRow('深淺色', '', dropdown('appearance', s.appearance || 'system', LOOKS, 'data-look="appearance"'))}${settingRow('字體大小', '所有畫面的文字與按鈕一起放大或縮小', dropdown('textSize', s.textSize || 'normal', TEXT_SIZES, 'data-look="textSize"'))}${settingRow('通知', 'Mac 和配對的手機何時跳出通知。只寫 Bot 或群組名稱，不含對話內容', dropdown('noticeLevel', noticeLevel(s), NOTICE_LEVELS, 'data-notice-level'))}${settingRow('目前版本', `${u.current ? 'Zook ' + esc(u.current) : '測試用的 Zook（沒有版本號）'} · ${status}`, u.available ? '<button class="primary" data-action="update-open">更新</button>' : '<button class="secondary" data-action="update-check">檢查更新</button>')}</div>`;
  }
  document.addEventListener('change', async e => {
    if (e.target.dataset.noticeLevel === undefined) return;
    try { state.data.settings = await post('settings', noticeBody(e.target.value), 'PATCH'); } catch (err) { toast(err.message); render(true); refresh().catch(() => {}); }
  });

  // 個人化: 自訂指示 (原「固定規則」), 能力 (上網 and 內建瀏覽器 are one switch), 記憶 (no page of its own any more).
  function personalTab() {
    const s = state.data.settings, f = s.features || {};
    return `${rulesSection()}<h2 class="settings-h">能力</h2><div class="setting-list">${settingRow('上網', 'Bot 可以上網查資料、開網頁截圖（開網頁每次先問你，不能登入）。Codex 上網、Cursor 抓網頁不經過 Zook 的檢查，不會先問你', toggle('data-web-access', s.webSearch === true, '上網'))}${settingRow('圖片生成', '請 Bot 畫圖或做圖片', toggle('data-image-on', f.image === true, '圖片生成'))}</div><h2 class="settings-h">記憶</h2>${memoryList()}`;
  }
  document.addEventListener('change', async e => {
    const web = e.target.dataset.webAccess !== undefined, image = e.target.dataset.imageOn !== undefined;
    if (!web && !image) return;
    const st = state.data.settings, on = e.target.checked;
    const body = web ? {webSearch: on, features: {...(st.features || {}), browser: on}} : {features: {...(st.features || {}), image: on}};
    try { state.data.settings = await post('settings', body, 'PATCH'); } catch (err) { e.target.checked = !on; toast(err.message); refresh().catch(() => {}); }
  });
  function memoryList() {  // a plain list (#298): the Bots keep it; 刪除 was there before and stays
    const mems = [...(state.data.memories || [])].reverse();
    const who = id => state.data.bots.find(b => b.id === id)?.name;
    // A Bot's own memory outlives the Bot; saying who wrote it would only repeat that the Bot is gone.
    const line = m => m.botId && !who(m.botId) ? '原 Bot 已刪除，沒有 Bot 會用到' : (m.botId ? who(m.botId) : '所有 Bot 共用') + ' · 由 ' + (who(m.createdBy) || '已刪除的 Bot') + ' 記住';
    return `<p class="muted small settings-note">Bot 自己記住的偏好。要改請直接跟 Bot 說「記住…」或「忘掉…」。</p>${mems.length ? `<div class="plain-rows">${mems.map(m => `<div class="plain-row"><div class="plain-copy"><strong>${esc(m.content)}</strong><span>${esc(line(m))} · ${esc(formatDate(m.createdAt))}</span></div><div class="plain-actions"><button class="secondary small-btn danger-text" data-action="delete-memory" data-id="${esc(m.id)}">刪除</button></div></div>`).join('')}</div>` : '<div class="blank">還沒有記憶。</div>'}`;
  }

  // 裝置: only your own phone and your own Macs (#360). 中繼伺服器 and 多台 Mac 同步 are set once, under 進階.
  const OWN_DEVICES = '只用在你自己的裝置，不要給別人用你的訂閱。';
  function deviceTab() {
    const r = state.remote;
    const phone = !r ? loadingBlock('正在讀取…') : !r.available ? '' : (() => {
      const status = !r.enabled ? '' : r.connected ? '已連上。' : '<span class="error-text">連不上中繼伺服器，請確認網址正確、這台 Mac 有連上網路。</span>';
      const when = d => d ? formatDate(d) : '尚未使用';
      const devices = r.devices.length ? r.devices.map(d => `<div class="setting-row device-row"><div class="setting-copy"><strong>${esc(d.name)}${d.online ? ' <span class="pill ok">連線中</span>' : ''}</strong><span>${d.stale ? '<span class="error-text">需要重新配對</span> · ' : ''}配對於 ${esc(formatDate(d.createdAt))} · 最後使用：${esc(when(d.lastSeenAt))}</span></div><div class="setting-control"><button class="secondary small-btn" data-action="remote-revoke" data-id="${esc(d.id)}">撤銷</button></div></div>`).join('') : '<p class="muted small">還沒有配對任何手機。</p>';
      return `<h2 class="settings-h">手機</h2><div class="setting-list">${settingRow('手機連線', '已配對的手機可以對話和核准，內容全程加密；30 天沒用會自動失效。' + status, toggle('data-remote-enabled', r.enabled, '手機連線'))}</div><div class="remote-devices"><div class="remote-devices-head"><strong>已配對的手機</strong><button class="secondary small-btn" data-action="remote-pair" ${r.enabled ? '' : 'disabled'}>配對新手機</button></div>${r.devices.some(d => d.stale) ? '<p class="muted small">這台 Mac 的連線資料損壞，已重新建立。標示「需要重新配對」的手機連不上了，請先撤銷，再按「配對新手機」。</p>' : ''}${devices}</div>`;
    })();
    const relay = r?.available ? settingRow('中繼伺服器', '手機透過它連到這台 Mac，以 wss:// 開頭。', `<input class="relay-input" data-remote-relay value="${esc(r.relayUrl)}" placeholder="wss://…" aria-label="中繼伺服器網址" spellcheck="false">`) : '';
    return `<p class="settings-note own-devices">${OWN_DEVICES}</p>${phone}${state.sync?.moved ? syncSection() : ''}${settingsFold('settingsDevice', `<div class="setting-list">${relay}</div>${state.sync?.moved ? '' : syncSection()}`)}`;  // a paused copy is said outside 進階 (#421)
  }

  // 資料控管: 自動備份 (one menu), 立即備份 and the list, 最近刪除 (moved from the usage page), 活動紀錄 (a link, no menu entry).
  const BACKUP_AUTO = [{id: 'off', name: '關閉'}, {id: 'daily', name: '每天'}, {id: 'weekly', name: '每週'}];
  function dataTab() {
    const info = state.backupInfo, cfg = info?.settings, list = state.backups;
    const rows = !list ? loadingBlock('正在讀取備份…') : list.length ? `<div class="plain-rows">${list.map(b => `<div class="plain-row"><div class="plain-copy"><strong>${esc(formatDate(b.at))}${b.label ? ' · ' + esc(b.label) : ''}</strong><span>${esc(b.kindName)} · ${fmtSize(b.size)}${b.hasFiles ? ' · 含檔案' : ''}</span></div><div class="plain-actions backup-row-actions"><button class="secondary small-btn" data-up="backup-restore" data-id="${esc(b.name)}">還原</button><button class="secondary small-btn danger-text" data-up="backup-delete" data-id="${esc(b.name)}">刪除</button></div></div>`).join('')}</div>` : '<div class="blank">還沒有備份。</div>';
    const auto = cfg ? settingRow('自動備份', 'Bot、對話、記憶、知識、排程與設定。密碼和金鑰留在鑰匙圈，不會放進備份', dropdown('backupAuto', cfg.auto ? cfg.every : 'off', BACKUP_AUTO, 'data-backup-auto')) : '';
    const running = info?.running ? '<p class="muted small">正在建立含檔案的備份…完成後會出現在下面。</p>' : info?.restoring ? '<p class="muted small">正在補回備份裡的檔案…</p>' : '';
    const gone = (state.botUsage?.bots || []).filter(r => r.restorable);
    const trash = `<h2 class="settings-h">最近刪除的 Bot</h2>${!state.botUsage ? loadingBlock('正在讀取…') : gone.length ? `<div class="plain-rows">${gone.map(r => `<div class="plain-row"><div class="plain-copy"><strong>${esc(r.name)}</strong><span>對話都還在</span></div><div class="plain-actions"><button class="secondary small-btn" data-up="restore-bot" data-id="${esc(r.botId)}">喚回</button></div></div>`).join('')}</div>` : '<div class="blank">沒有可以喚回的 Bot。</div>'}`;
    return `<h2 class="settings-h" id="settings-backup">備份</h2><div class="setting-list">${auto}</div><div class="setting-actions backup-actions"><button class="primary" data-up="backup-now" ${info?.running ? 'disabled' : ''}>立即備份</button></div>${running}${rows}${trash}<h2 class="settings-h">活動紀錄</h2><div class="setting-list">${settingRow('活動紀錄', '每次回覆、設定變更、核准和對外動作的紀錄', '<button type="button" class="secondary" data-action="page" data-id="activity">查看</button>')}</div>${settingsFold('settingsData', backupMore(info, cfg))}`;
  }
  function backupMore(info, cfg) {
    if (!cfg) return '';
    const size = `${info.filesSize == null ? '正在計算檔案大小' : info.filesSize ? `目前約 ${fmtSize(info.filesSize)}` : '目前沒有檔案'}；超過 ${fmtSize(info.filesLimit)} 時這次只備份資料。`;
    const where = `${esc(cfg.folder)}${cfg.missing ? '<br><span class="error-text">選的資料夾現在找不到，暫時存在預設位置。</span>' : ''}`;
    return `<div class="setting-list">${settingRow('包含檔案', '附件、群組檔案、知識庫的檔案和 Bot 產出。名稱像金鑰或密碼的檔案不會放進去，活動紀錄會列出來。' + esc(size), toggle('data-backup-set="withFiles"', cfg.withFiles, '包含檔案'))}${settingRow('備份位置', where + (cfg.isDefault ? '（預設位置）' : ''), `<div class="backup-place"><button class="secondary small-btn" data-up="backup-folder">選擇資料夾</button>${cfg.isDefault ? '' : '<button class="secondary small-btn" data-up="backup-folder-reset">改回預設</button>'}<button class="secondary small-btn" data-up="backup-reveal">在 Finder 顯示</button></div>`)}${settingRow('搬到別台 Mac', '「匯出成檔案」下載一份資料（不含檔案）；在新的 Mac 按「匯入備份檔」加入清單，再按「還原」。加入的檔案最多留 5 份', '<div class="backup-place"><button class="secondary small-btn" data-action="export">匯出成檔案</button><button class="secondary small-btn" data-up="backup-pick">匯入備份檔</button><input type="file" id="backup-file" accept=".json,.gz,application/json,application/gzip" hidden></div>')}</div>`;
  }
  document.addEventListener('change', async e => {
    if (e.target.dataset.backupAuto === undefined) return;
    const v = e.target.value, backup = v === 'off' ? {auto: false} : {auto: true, every: v};
    try { state.data.settings = await post('settings', {backup}, 'PATCH'); await loadUpkeep('settings'); } catch (err) { toast(err.message); render(true); refresh().catch(() => {}); }
  });
