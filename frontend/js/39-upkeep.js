  // Backups, the activity record, usage budgets and the rules every Bot follows.
  const fmtTokens = n => fmtTok(n);  // the usage page's one unit (32-usage.js)
  const fmtSize = n => n >= 1073741824 ? +(n / 1073741824).toFixed(1) + ' GB' : n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';

  function rulesSection() {
    const rules = state.data.settings.rules || '';
    return `<h2 class="settings-h">自訂指示</h2><p class="muted small settings-note">所有 Bot 每次回覆都會遵守，比各自的工作指示優先。打完字就會自動存好。</p><form id="rules-form" class="rules-form"><textarea name="rules" maxlength="10000" rows="5" aria-label="自訂指示" placeholder="例如：一律用繁體中文回答。金額一律標示幣別。">${esc(rules)}</textarea><div class="rules-status" data-saved-for="自訂指示"></div></form>`;
  }

  const BUDGET_OVER = [{id: 'warn', name: '只提醒', hint: '繼續回覆'}, {id: 'switch', name: '改用備用模型', hint: '沒有備用模型時照常回覆'}, {id: 'stop', name: '停止回覆', hint: '到下個月或調高上限為止'}];
  function budgetSection() {
    const b = state.budget;
    if (!b) return `<section class="usage-block"><h2>用量預算</h2>${loadingBlock('正在讀取預算…')}</section>`;
    if (b.error) return `<section class="usage-block"><h2>用量預算</h2><div class="blank error-text">${esc(b.error)}</div></section>`;
    const limits = b.limits.map(n => ({id: String(n), name: n ? fmtTokens(n) + ' Token' : '不限'}));
    const rows = b.items.map(x => {
      const pct = x.limit ? Math.min(100, Math.round(x.used / x.limit * 100)) : 0;
      const used = x.limit ? `本月已用 ${fmtTokens(x.used)}（${pct}%）` : `本月已用 ${fmtTokens(x.used)}`;
      return settingRow(esc(x.name), `${used}${x.limit ? `<span class="budget-bar ${x.state}"><i style="width:${pct}%"></i></span>` : ''}`, dropdown('budget-' + x.id, String(x.limit), limits, `data-budget="${esc(x.id)}"`));
    }).join('');
    return `<section class="usage-block"><h2>用量預算</h2><p class="muted small settings-note">每月上限，只計算 Zook 送出的回覆（輸入加輸出）。達 80% 和用完時會通知。</p><div class="setting-list">${settingRow('預算用完時', b.over === 'switch' ? '「改用備用模型」照各 Bot 的「備用模型」換。' + FALLBACK_LINK : '', dropdown('budgetOver', b.over, BUDGET_OVER, 'data-budget-over'))}${rows}</div></section>`;
  }

  // The activity page: 39b-activity.js.

  async function loadUpkeep(p) {
    const fill = async (key, path, pick) => {
      try { const out = await api(path); state[key] = pick ? pick(out) : out; } catch (e) { state[key] = pick ? [] : {error: e.message}; }
      if (key === 'backupInfo') state.backups = state.backupInfo.items || [];
      if (state.page === p) render(true);
    };
    if (p === 'schedules') fill('sync', 'sync');  // the other Macs' schedules, shown read only (schedview.py)
    if (p === 'settings') { fill('backupInfo', 'backups'); fill('sync', 'sync'); fill('botUsage', 'usage/bots'); }  // botUsage: 資料控管's 最近刪除
    if (p === 'usage') fill('budget', 'budget');
    if (p === 'activity') loadActivity();  // 39b-activity.js
  }

  document.addEventListener('click', async e => {
    const el = e.target.closest?.('[data-up]');
    if (!el) return;
    const id = el.dataset.id;
    try {
      if (el.dataset.up === 'act-open') { state.activityOpen = state.activityOpen === id ? '' : id; render(true); return; }
      if (el.dataset.up === 'backup-now') backupNameForm();
      if (el.dataset.up === 'backup-pick') $('#backup-file')?.click();
      if (el.dataset.up === 'backup-reveal') await post('backups/reveal');
      if (el.dataset.up === 'backup-folder' || el.dataset.up === 'backup-folder-reset') {
        const out = await post('backups/folder', el.dataset.up === 'backup-folder' ? {choose: true} : {reset: true});
        if (out.changed) { backupTake(out); toast('已更新備份位置'); }
      }
      if (el.dataset.up === 'backup-delete') await ask({title: '刪除這份備份？', lines: ['刪除後無法復原。現在的資料和其他備份不受影響。'], run: async () => { backupTake(await post('backups/' + encodeURIComponent(id), {}, 'DELETE')); }});
      if (el.dataset.up === 'backup-restore') await backupRestore(id);
    } catch (err) { toast(err.message); }
  });

  document.addEventListener('change', async e => {
    const t = e.target;
    try {
      if (t.id === 'backup-file' && t.files[0]) {
        const file = t.files[0]; t.value = '';
        let data;
        try { data = JSON.parse(await backupText(file)); } catch (_) { throw new Error('這不是 Zook 的備份檔。'); }
        await post('backups/file', {data}); await loadUpkeep('settings'); toast('已加入備份清單，按「還原」才會套用。加入的檔案最多留 5 份，超過會移除最早加入的。');
      } else if (t.dataset.backupSet !== undefined) {
        const key = t.dataset.backupSet, value = t.type === 'checkbox' ? t.checked : key === 'keep' ? Number(t.value) : t.value;
        state.data.settings = await post('settings', {backup: {[key]: value}}, 'PATCH'); await loadUpkeep('settings'); toast('已更新備份設定');
      } else if (t.dataset.budget !== undefined) {
        state.data.settings = await post('settings', {budgets: {[t.dataset.budget]: Number(t.value)}}, 'PATCH'); await loadUpkeep('usage'); toast('已更新預算');
      } else if (t.dataset.budgetOver !== undefined) {
        state.data.settings = await post('settings', {budgetOver: t.value}, 'PATCH'); await loadUpkeep('usage'); toast('已更新');
      } else if (t.dataset.activityResult !== undefined) {
        state.activityResult = t.value; state.activityOpen = ''; await loadUpkeep('activity');
      }
    } catch (err) { toast(err.message); }
  });

  document.addEventListener('submit', e => { if (e.target.id === 'rules-form') e.preventDefault(); });  // saved as it is typed (38c-settings.js)

  // Skill templates (#364): 「從範本開始」 in the 新增 Skill window; one click adds one.
  function templateSections() {
    if (!state.templates) { api('skill-templates').then(x => { state.templates = x.items; const box = $('#skill-form [data-templates]'); if (box) box.outerHTML = templateSections(); }).catch(() => { state.templates = []; }); return '<div data-templates></div>'; }
    const left = state.templates.filter(t => !t.added);
    if (!left.length) return '';
    const card = t => `<article class="dir-card catalog-card template-card">${itemIcon(t.name)}<div class="dir-body"><div class="dir-title"><h3 title="${esc(t.name)}">${esc(t.name)}</h3><button class="primary small-btn" data-up="template-add" data-id="${esc(t.id)}" aria-label="加入「${esc(t.name)}」">加入</button></div><p class="dir-desc">${esc(t.description.replace(/。$/, ''))}</p><div class="dir-meta"><span>${esc(t.category)}</span></div></div></article>`;
    return `<details class="advanced skill-templates"><summary>從範本開始</summary><p class="muted small">寫好的常用 Skill，按一下加入，所有 Bot 都能用。</p><div class="dir-grid">${left.map(card).join('')}</div></details>`;
  }
  document.addEventListener('click', async e => {
    const el = e.target.closest?.('[data-up="template-add"]');
    if (!el) return;
    el.disabled = true;
    try {
      const made = await post('skills/template', {id: el.dataset.id});
      state.templates = (await api('skill-templates')).items; state.integrations = await api('integrations');
      // The new Skill is shown first under 已開啟, marked, and brought into view (#183).
      state.dirFresh = (state.integrations.skills || []).find(x => x.source === 'zook' && x.name === made.name)?.id || '';
      if ($('#skill-form')) closeModal();
      render(true); toast('已加入「' + made.name + '」，放在「已開啟」最上面，所有 Bot 都能用');
      document.querySelector(`[data-card="${CSS.escape(state.dirFresh)}"]`)?.scrollIntoView({behavior: 'smooth', block: 'center'});
    } catch (err) { el.disabled = false; toast(err.message); }
  });

  // Schedule form: choosing the folder a triggered schedule watches.
  document.addEventListener('click', async e => {
    const el = e.target.closest?.('[data-up="pick-watch"]');
    if (!el) return;
    try {
      const picked = (await post('choose-folder')).path, box = el.closest('.watch-pick');
      if (picked && box) { box.querySelector('input').value = picked; box.querySelector('.watch-path').textContent = picked; }
    } catch (err) { toast(err.message); }
  });

  // Voice input: the Mac app listens and sends the words back; they are added to what is already typed.
  const VOICE_ERRORS = {interrupted: '語音辨識中斷，請再試一次。', mic: '沒有麥克風權限。請到「系統設定 → 隱私權與安全性 → 麥克風」打開 Zook。', speech: '沒有語音辨識權限。請到「系統設定 → 隱私權與安全性 → 語音辨識」打開 Zook。', unavailable: '這台 Mac 目前無法辨識這個語言。'};
  function toggleVoice() {
    const bridge = window.webkit?.messageHandlers?.zookVoice;
    if (!bridge) { toast('語音輸入要在 Zook App 裡使用'); return; }
    if (state.voice) { bridge.postMessage({stop: true}); return; }
    state.voice = {base: $('#chat-input')?.value || '', key: pendingKey()};
    bridge.postMessage({start: true, lang: ''});  // #364: the system's language, no choice in 設定
  }
  window.zookVoice = info => {
    if (!info || !state.voice) return;
    if (info.state === 'listening') { document.body.dataset.voice = 'on'; toast(info.onDevice ? '正在聽，再按一次麥克風結束' : '正在聽（由 Apple 的語音服務辨識），再按一次結束'); }
    if (info.state === 'partial' && typeof info.text === 'string' && state.voice.key === pendingKey()) {
      const input = $('#chat-input'), base = state.voice.base;
      if (input) { input.value = (base + (base && !/\s$/.test(base) ? ' ' : '') + info.text).slice(0, 30000); updateInputMirror(); }
    }
    if (info.state === 'ended' || info.state === 'error') {
      delete document.body.dataset.voice; state.voice = null;
      if (info.state === 'error') toast(VOICE_ERRORS[info.reason] || '語音輸入無法啟動。'); else $('#chat-input')?.focus();
    }
  };
  // Several Macs kept alike through a folder they all see.
  const SYNC_JOIN = [{id: 'replace', name: '換成同步資料夾的內容', hint: '這台現有的 Bot、對話、知識和記憶會先備份再移除'}, {id: 'merge', name: '兩邊合併', hint: '這台現有的資料也會出現在其他 Mac；內容不同時以同步資料夾為準，停止同步後只在這台改過的除外'}];
  const SYNC_MINE = {id: 'mine', name: '以這台還原後的內容為準', hint: '其他 Mac 上較新的版本也會被取代'};  // only after a restore
  // restored: when a backup was put back here, or ''. 以這台為準 is chosen beforehand only within a week of that.
  function syncJoinForm(found, restored) {
    const names = found.others.map(o => o.name).join('、'), age = Date.now() - Date.parse(restored), recent = age > -864e5 && age <= 7 * 864e5;
    const joins = SYNC_JOIN.filter(j => found.others.length || j.id !== 'replace'), choices = restored ? [SYNC_MINE, ...joins] : joins;
    const there = [names ? `這個資料夾已有其他 Mac 的資料：${esc(names)}。` : '', found.unread ? '有其他 Mac 的資料還讀不到，可能還在下載。' : names ? '' : '這個資料夾裡沒有讀到其他 Mac 的資料。'].join('');
    const told = restored ? `<p class="muted small">這台${isNaN(age) ? '' : '在 ' + esc(formatDate(restored)) + ' '}還原過備份。選「以這台還原後的內容為準」時，第一次同步兩邊都有的資料都用這台的，其他 Mac 較新的版本也會被取代；只有其他 Mac 才有的會留著，內容不同的對話另存副本。之後照一般規則同步。</p><p class="muted small">請先把每台 Mac 的 Zook 更新到最新版，蓋掉前才會先備份。</p>` : '';
    return `<form id="sync-form" data-folder="${esc(found.folder)}"><div class="modal-body"><p class="muted">${there}</p><div class="field">這台 Mac 現有的資料${dropdown('join', restored ? recent ? 'mine' : 'merge' : 'replace', choices, '', '這台 Mac 現有的資料')}</div>${told}</div><div class="modal-foot"><button type="button" class="secondary" data-action="close-modal">取消</button><button class="primary">開始同步</button></div></form>`;
  }
  function syncSection() {
    const s = state.sync;
    const note = '<p class="muted small settings-note">選一個每台 Mac 都看得到的資料夾（例如 iCloud 雲碟）。只同步你自己的 Mac：Bot、對話、知識、記憶和自訂指示；密碼、登入、連接器、權限、群組和檔案留在各自的 Mac。排程只在建立它的 Mac 執行；名稱、內容和時間會放進同步資料夾，讓其他 Mac 看得到，但不能改、不能執行。</p>';
    if (!s) return `<h3 class="settings-h">多台 Mac 同步</h3>${note}${loadingBlock('正在讀取…')}`;
    if (s.moved) return `<h3 class="settings-h">多台 Mac 同步</h3>${note}<p class="settings-note error-text">${esc(s.saveError || '這份資料看起來是複本或搬過位置，已暫停同步。')}</p><div class="setting-list">${settingRow('接回同步', '以新的裝置身分加入「' + esc(s.folder) + '」，這份資料會和其他 Mac 合併', toggle('data-sync-resume', false, '接回同步'))}${settingRow('改選資料夾', '原本的資料夾不在了，或想換一個：以新的裝置身分加入選的資料夾', '<button class="secondary" data-up="sync-pick">選擇資料夾</button>')}${settingRow('停止同步', '不再和其他 Mac 同步；同步資料夾裡的檔案不會被動到', '<button class="secondary" data-up="sync-stop">停止同步</button>')}</div>`;  // #421
    if (!s.on) return `<h3 class="settings-h">多台 Mac 同步</h3>${note}<div class="setting-list">${settingRow('同步資料夾', '尚未設定', '<button class="secondary" data-up="sync-pick">選擇資料夾</button>')}</div>`;
    const others = (s.others || []).map(o => o.name).join('、');
    const status = s.lastError ? `<span class="error-text">${esc(s.lastError)}</span>` : `${s.lastAt ? '上次同步 ' + esc(formatDate(s.lastAt)) : '尚未同步'}${others ? ' · 其他 Mac：' + esc(others) : ' · 還沒有其他 Mac 加入'}`;
    return `<h3 class="settings-h">多台 Mac 同步</h3>${note}<div class="setting-list">${settingRow('同步資料夾', esc(s.folder), '<button class="secondary" data-up="sync-stop">停止同步</button>')}${settingRow('這台 Mac：' + esc(s.deviceName), status, '<button class="secondary" data-up="sync-now">立即同步</button>')}</div>`;
  }
  document.addEventListener('click', async e => {
    const el = e.target.closest?.('[data-up^="sync-"]');
    if (!el) return;
    try {
      if (el.dataset.up === 'sync-pick') {
        const picked = (await post('choose-folder')).path;
        if (!picked) return;
        const found = await post('sync/check', {folder: picked});
        if (!found.others.length && !state.sync?.restored) { state.sync = await post('sync', {folder: found.folder, join: 'merge'}); render(true); toast('已開始同步'); return; }
        modal('加入同步', syncJoinForm(found, state.sync?.restored));
      }
      if (el.dataset.up === 'sync-now') { el.disabled = true; state.sync = await post('sync/now'); await refresh(); toast(state.sync.lastError || '已同步'); }
      if (el.dataset.up === 'sync-stop' && await ask({title: '停止同步？', lines: ['這台 Mac 的資料會留著，只是不再和其他 Mac 同步。'], ok: '停止同步'})) { state.sync = await post('sync', {}, 'DELETE'); render(true); toast('已停止同步'); }
    } catch (err) { toast(err.message); render(true); }
  });
  document.addEventListener('change', async e => {
    if (!e.target.matches('[data-sync-resume]')) return;
    try { state.sync = await post('sync', {folder: state.sync.folder, join: 'merge'}); await refresh(); toast('已接回同步'); }
    catch (err) { toast(err.message); render(true); }
  });
  document.addEventListener('submit', async e => {
    if (e.target.id !== 'sync-form') return;
    e.preventDefault();
    try { state.sync = await post('sync', {folder: e.target.dataset.folder, join: new FormData(e.target).get('join')}); closeModal(); await refresh(); toast(state.sync.lastError || '已開始同步'); }
    catch (err) { toast(err.message); }
  });

  function backupTake(out) { state.backupInfo = out; state.backups = out.items || []; render(true); }
  // While a backup with files is written, or files are put back, the list is looked at again until it is done.
  function backupWatch() {
    clearTimeout(backupWatch.timer);
    backupWatch.timer = setTimeout(async () => {
      try { const out = await api('backups'); const was = state.backupInfo; backupTake(out); if (out.running || out.restoring) return backupWatch(); if (was?.running || was?.restoring) toast(out.lastNote || '備份已完成'); } catch (_) {}
    }, 1500);
  }
  // 立即備份: a name of its own, and what it holds.
  function backupNameForm() {
    const files = state.backupInfo?.settings?.withFiles;
    modal('立即備份', `<form id="backup-name-form"><div class="modal-body"><label class="detail-title" for="backup-label">名稱（可不填）</label><input id="backup-label" name="label" maxlength="40" placeholder="例如：搬家前"><p class="muted small">${files ? '這份會包含檔案（附件、群組檔案、Bot 產出），檔案多時要等一下。' : '這份不含檔案。要一起備份檔案，請先打開「包含檔案」。'}存在備份位置，之後在清單裡一鍵還原。手動備份最多留 20 份，超過會刪掉最舊的。</p></div><div class="modal-foot"><button type="button" class="secondary" data-action="close-modal">取消</button><button class="primary">備份</button></div></form>`);
  }
  document.addEventListener('submit', async e => {
    if (e.target.id !== 'backup-name-form') return;
    e.preventDefault();
    try {
      const out = await post('backups', {label: e.target.elements.label.value}); closeModal(); backupTake(out);
      if (out.pending) { toast('正在備份檔案，完成後會通知'); backupWatch(); } else toast('已備份');
    } catch (err) { toast(err.message); }
  });
  const backupNames = list => list.slice(0, 5).map(n => `「${n}」`).join('、') + (list.length > 5 ? ` 等 ${list.length} 個` : '');
  const skillsLost = list => list?.length ? `<p>這些 Skill 沒有回來，因為檔案已經不在這台 Mac，備份也不含 Skill 的檔案：${esc(list.map(n => `「${n}」`).join('、'))}。</p>` : '';
  const connectorsTold = r => (r.connectorKeys?.length ? `<p>這些連接器要重新貼上金鑰才能用（備份不含金鑰），請到「Skills 與連接器」編輯：${esc(r.connectorKeys.map(n => `「${n}」`).join('、'))}。</p>` : '')
    + (r.connectorsSkipped?.length ? `<p>這些連接器沒有回來，因為備份裡的設定不完整，無法使用：${esc(r.connectorsSkipped.map(n => `「${n}」`).join('、'))}。</p>` : '');
  // 還原: say first what will be gone and who is busy; afterwards, what came back and what was held in (#50).
  async function backupRestore(name, again) {
    const p = await api('backups/' + encodeURIComponent(name) + '/preview');
    const b = p.backup, item = (state.backups || []).find(x => x.name === name), lost = p.lost;
    const gone = [lost.bots.length ? `${lost.bots.length} 個 Bot（${backupNames(lost.bots)}）` : '', lost.groups.length ? `${lost.groups.length} 個群組（${backupNames(lost.groups)}）` : '', lost.chats ? `${lost.chats} 段對話` : '', lost.messages ? `${lost.messages} 則訊息` : '', lost.memories ? `${lost.memories} 則記憶` : ''].filter(Boolean);
    const busyNames = p.busy.map(x => x.type === 'group' ? `群組「${x.name}」` : `Bot「${x.name}」`).join('、');
    const lines = [
      `會換成 ${formatDate(item?.at)}${p.label ? '「' + p.label + '」' : ' '}的備份：${b.bots} 個 Bot、${b.groups} 個群組、${b.chats} 段對話、${b.memories} 則記憶。`,
      gone.length ? `現在有、備份裡沒有的 ${gone.join('、')}會消失。` : '和現在相比，沒有會消失的 Bot、群組、對話或記憶。',
      p.back.length ? `備份裡有、現在已刪除的 ${backupNames(p.back)} 會回來，權限先收窄為只限工作資料夾、先問。` : '',
      p.hasFiles ? '這份含檔案：只補回現在不見的檔案，不覆蓋現有檔案。' : '這份不含檔案，現有的附件和產出不受影響。',
      '還原前的資料會另存一份「還原前」備份，想反悔就還原那一份。',
      p.syncOn ? '多台 Mac 同步會先停止。之後重新開啟時，要選「以這台還原後的內容為準」，第一次同步才不會換成其他 Mac 的版本。' : '',
      busyNames ? `${busyNames}正在回覆。按「停止後還原」會先停止它們。` : ''];
    // Stopping and restoring are one request (backupplus.py), so a message waiting in line cannot start in between. The button shows
    // 還原中… meanwhile. Something that started answering after this was shown is asked about once more, now with its name.
    let done;
    try {
      if (!(await ask({title: '還原這份備份？', lines, ok: busyNames ? '停止後還原' : '還原', working: '還原中…', danger: !!gone.length,
                        run: async () => { done = await post('backups/' + encodeURIComponent(name) + '/restore', p.busy.length ? {stop: true} : {}); }}))) return;
    } catch (err) {
      // Asked again only when someone is answering now (not when files are still being put back): never by the words of the error.
      if (err.status === 409 && !again && (await api('backups/' + encodeURIComponent(name) + '/preview').catch(() => ({busy: []}))).busy.length) return backupRestore(name, true);
      throw err;
    }
    await refresh(); await loadUpkeep('settings');
    const r = done.restored, halted = (done.stopped || []).map(x => x.type === 'group' ? `群組「${x.name}」` : `Bot「${x.name}」`).join('、');
    const body = [`<p>現在有 ${r.bots} 個 Bot、${r.groups} 個群組、${r.chats} 段對話。</p>`,
      halted ? `<p>還原前先停止了${esc(halted)}的回覆。</p>` : '',
      done.held?.length ? `<p>${esc(backupNames(done.held))}的權限先收窄為只限工作資料夾、先問。要放寬請在 Bot 的「編輯設定」改。</p>` : '',
      skillsLost(done.skillsLost), connectorsTold(done),
      done.filesPending ? '<p>正在補回備份裡不見的檔案，完成後會通知。</p>' : '',
      done.syncStopped ? '<p class="muted">多台 Mac 同步已停止。到設定重新開啟時，要選「以這台還原後的內容為準」，第一次同步才不會換成其他 Mac 的版本。</p>' : '',
      '<p class="muted">想回到還原前的樣子：在備份清單找「還原前」那一份，按「還原」。</p>'].join('');
    modal('已還原', `<div class="modal-body">${body}</div>`, '<div class="modal-foot"><button class="primary" data-action="close-modal">知道了</button></div>');
    if (done.filesPending) backupWatch();
  }

  // A backup is one compressed file; older ones are plain text.
  async function backupText(file) {
    const head = new Uint8Array(await file.slice(0, 2).arrayBuffer());
    if (head[0] !== 0x1f || head[1] !== 0x8b) return file.text();
    return new Response(file.stream().pipeThrough(new DecompressionStream('gzip'))).text();
  }

  // The data file could not be read at startup: say once what Zook did about it.
  function recoveryNotice() {
    const r = state.data?.settings?.recovered;
    if (!r || state.recoveryShown || document.querySelector('.modal')) return;
    state.recoveryShown = true;
    const short = (r.chats || []).filter(c => c.missing > 0).map(c => `<li>${esc(c.name)}：少了 ${Number(c.missing)} 則訊息</li>`).join('');
    const chats = (r.chats || []).filter(c => !(c.missing > 0)).map(c => `<li>${esc(c.name)}：${c.backup ? `已改用 ${esc(formatDate(c.backupAt))} 的備份` : '沒有備份可用，目前是空的'}</li>`).join('');
    const lost = (short ? `<p>下面的對話有訊息沒有存進磁碟（可能是空間不足），已經找不回來：</p><ul class="steps">${short}</ul>` : '') + (chats ? `<p>下面的對話檔案無法讀取，其他對話不受影響：</p><ul class="steps">${chats}</ul><p class="muted">損壞的檔案沒有刪除，留在 Zook 資料夾的 chats 裡，檔名結尾是 .damaged。</p>` : '');
    const done = '<div class="modal-foot"><button class="primary" data-up="recovery-ok">知道了</button></div>';
    if (r.chatsOnly) return modal(chats ? '有對話無法讀取' : '有訊息沒有存到', `<div class="modal-body">${lost}</div>`, done);
    const kept = r.chatsKept ? '對話內容各自存在自己的檔案裡，沒有受影響；' : '';
    const what = r.backup ? `${kept}Bot 清單、設定、排程等已改用 ${esc(formatDate(r.backupAt))} 的備份，那之後對它們的變動沒有保留。` : r.chatsKept ? '找不到可用的備份，所以 Bot 清單與設定從全新的狀態開始。原本的對話檔案沒有刪除，留在 Zook 的資料夾裡。' : '找不到可用的備份，所以從全新的狀態開始。';
    modal('資料檔無法讀取', `<div class="modal-body"><p>Zook 的資料檔損壞了。${what}</p>${r.adopted > 0 ? `<p class="muted">有 ${Number(r.adopted)} 個備份之後才開始的對話，已經放回原本的 Bot。</p>` : ''}${lost}${skillsLost(r.skillsLost)}${connectorsTold(r)}${r.kept ? `<p class="muted">損壞的檔案沒有刪除，改名為 <code>${esc(r.kept)}</code>，留在 Zook 的資料夾裡。</p>` : ''}${r.backup ? '<p class="muted">多台 Mac 同步如果原本開著，已經先停止，確認資料後再到設定重新開啟，選「以這台還原後的內容為準」。</p>' : ''}</div>`, done);
  }
  document.addEventListener('click', async e => {
    if (!e.target.closest?.('[data-up="recovery-ok"]')) return;
    try { state.data.settings = await post('settings', {recoveredSeen: true}, 'PATCH'); } catch (_) {}
    closeModal();
  });

  // Bringing a deleted Bot back from the usage page.
  document.addEventListener('click', async e => {
    const el = e.target.closest?.('[data-up="restore-bot"]');
    if (!el) return;
    el.disabled = true;
    try {
      const bot = await post('bots/' + encodeURIComponent(el.dataset.id) + '/restore');
      await refresh(); state.botUsage = await api('usage/bots'); render(true);
      toast('已喚回「' + bot.name + '」，對話都還在');
    } catch (err) { el.disabled = false; toast(err.message); }
  });

