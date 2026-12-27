  // Group discussions: host, discussion mode, turn limit, conclusion cards, cross-checks and shared files.
  // #106: what each way does, in plain words; 主持人分工 (one pass, in the conversation) and 自動 (a task board, several rounds) say how they differ.
  // #379: three ways; 輪流 became 自由, and 辯論、比較 are under 進階 at the end of the menu.
  const GROUP_MODE_OPTIONS = [{id: 'free', name: '自由', hint: '跟問題有關的成員回覆，彼此可以 @ 接話；有主持人時由他帶討論和收尾'}, {id: 'split', name: '主持人分工', hint: '一輪做完：主持人在對話裡分好工，成員各做一部分（有先後的依序做），主持人核對後合成一份答案'}, {id: 'auto', name: '自動（主持人決定）', hint: '多步驟的工作：主持人拆成幾項、列在「任務板」派給成員，交出後由別家模型驗收，可以來回好幾輪直到完成'},
    {id: 'debate', name: '辯論', hint: '成員分正反兩方，各講兩輪互相反駁，最後裁定哪邊站得住', group: '進階'}, {id: 'compare', name: '比較', hint: '每位成員各自回答同一題、互相看不到，最後列出異同和最值得採用的', group: '進階'}];
  const savedGroupMode = g => GROUP_MODE_OPTIONS.some(o => o.id === g.mode) ? g.mode : 'free';  // a group saved as 輪流 discusses 自由
  if (!state.groupFiles) state.groupFiles = {};
  const groupHostId = g => 'hostId' in g ? g.hostId : (groupMembers(g).find(b => b.isAdmin)?.id || '');
  const autoReady = g => !!groupHostId(g) && groupMembers(g).length >= 2;  // 自動 needs a host and two members (#218)
  const currentGroupMode = g => { const mode = savedGroupMode(g); return mode === 'auto' && !autoReady(g) ? 'free' : mode; };
  const hostOptions = ids => [{id: '', name: '不設主持人'}, ...ids.map(id => state.data.bots.find(b => b.id === id)).filter(Boolean).map(b => ({id: b.id, name: b.name}))];
  // #296 驗收方式: who checks the work once it is handed in. A group from before it keeps telling the checker by its name until changed.
  const CHECK_MODES = ['auto', 'none', 'same', 'pick'];
  const CHECK_MODE_OPTIONS = [{id: 'auto', name: '自動請一位別家成員查核一次', hint: '預設：成員交件後，Zook 挑一位別家 AI 的成員只讀查核'}, {id: 'none', name: '不驗收', hint: '成員交完就結束，不另外查核'}, {id: 'same', name: '同家複查', hint: '請一位和製作成員同一家 AI 的成員只讀查核'}, {id: 'pick', name: '指定查核員', hint: '自己選一位成員負責查核'}];
  const checkModeOf = g => !g.id ? 'auto' : CHECK_MODES.includes(g.checkMode) ? g.checkMode : 'name';
  const checkModeOptions = g => (checkModeOf(g) === 'name' ? [{id: 'name', name: '照成員名稱判斷（舊群組沿用）', hint: '名稱或人格寫「查核、驗收、審核」等字的成員負責查核'}] : []).concat(CHECK_MODE_OPTIONS);
  const checkerOptions = (ids, host) => [{id: '', name: '請選一位成員'}, ...ids.filter(id => id !== host).map(id => state.data.bots.find(b => b.id === id)).filter(Boolean).map(b => ({id: b.id, name: b.name}))];
  const checkerRow = (ids, host, value) => settingRow('查核員', '只讀查核其他成員交的成果，不接製作的工作', dropdown('checkerId', ids.includes(value) && value !== host ? value : '', checkerOptions(ids, host)));
  // The member 自動 or 同家複查 would ask, the same way the server picks it (group_checkers): not the host, someone (the host too) left to make the work, the vendor that differs from (同家複查: matches) the most others, the later one on a tie.
  function autoChecker(ids, host, same) {
    const present = ids.filter(id => state.data.bots.some(b => b.id === id)), seats = present.filter(id => id !== host);
    if (!seats.length || present.length < 2) return '';
    const fam = Object.fromEntries(present.map(id => [id, botFamily(state.data.bots.find(b => b.id === id))]));
    const score = c => present.filter(x => x !== c && fam[x] && fam[c] && (fam[x] === fam[c]) === same).length;
    let best = '', top = -1;
    for (const c of seats) { const s = score(c); if (s >= top) { best = c; top = s; } }
    return top > 0 ? best : '';
  }
  function checkHint(form, ids, host) {
    const mode = form.elements.checkMode?.value, name = id => state.data.bots.find(b => b.id === id)?.name || '';
    if (mode === 'none') return '成員交完就結束，結果要你自己看。';
    if (mode === 'name') return '這個群組還沒選驗收方式，目前照成員名稱判斷誰查核；改選其他方式並儲存後就照新的方式。';
    if (mode === 'pick') return form.elements.mode?.value === 'debate' && ids.filter(id => state.data.bots.some(b => b.id === id)).length < 3 ? '「辯論」只有兩位成員時，查核員也要上場辯論，這次不另外查核。' : '';
    const pick = autoChecker(ids, host, mode === 'same'), seats = ids.filter(id => id !== host && state.data.bots.some(b => b.id === id));
    const debate = form.elements.mode?.value === 'debate' && ids.filter(id => state.data.bots.some(b => b.id === id)).length < 3 ? '「辯論」只有兩位成員時，查核員也要上場辯論，這次不另外查核。' : '';
    if (pick) return debate || `會請「${name(pick)}」在其他成員交件後查核一次（只讀，不接製作的工作）。`;
    if (!seats.length) return '主持人以外至少要一位成員，才會有人查核；目前不會查核。';
    const fam = botFamily(state.data.bots.find(b => b.id === seats[0]));
    if (mode === 'same') return '沒有和其他成員同一家的成員可以複查，這次不會查核；可以改選「自動請一位別家成員查核一次」。';
    return `成員都是 ${providerShort(fam) || '同一家'}，找不到別家的成員查核，這次不會查核；要查核請改選「同家複查」，或加一位別家的 Bot。`;
  }
  function syncChecker(form) {
    const ids = new FormData(form).getAll('botIds'), host = form.elements.hostId?.value || '', slot = form.querySelector('[data-checker-field]');
    if (!slot) return;
    slot.hidden = form.elements.checkMode?.value !== 'pick';
    slot.innerHTML = checkerRow(ids, host, form.elements.checkerId?.value || '');
  }
  function groupSettingRows(g, chosen) {
    const host = g.id ? groupHostId(g) : '';
    return `<div class="setting-list in-form"><div data-host-field>${settingRow('主持人', '負責開場分派、收斂討論和總結', dropdown('hostId', host, hostOptions([...chosen])))}</div>${settingRow('討論方式', '', dropdown('mode', savedGroupMode(g), GROUP_MODE_OPTIONS))}</div><p class="small error-text" data-group-problem role="alert" hidden></p><p class="muted small" data-group-hint hidden></p>`;
  }
  // #379: 回合上限 and 驗收方式 are under 更多選項; the defaults are enough for most groups.
  function groupMoreRows(g, chosen) {
    const host = g.id ? groupHostId(g) : '', limit = g.turnLimit || 4;
    return `<div class="setting-list in-form">${settingRow('回合上限', '要回答的成員都回一次算 1 回合；自動轉交、追問和插話後的回覆也算在內，到了就先停下，按「繼續」再做同樣的回合。「自動」不受這個上限，每 10 回合先問你要不要繼續', dropdown('turnLimit', String(limit), [4, 5, 8, 12, 16].map(n => ({id: String(n), name: n + ' 回合'}))))}${settingRow('驗收方式', '成員交件後要不要請另一位成員查核；只 @ 某位成員時不會查核', dropdown('checkMode', checkModeOf(g), checkModeOptions(g)))}<div data-checker-field ${checkModeOf(g) === 'pick' ? '' : 'hidden'}>${checkerRow([...chosen], host, g.checkerId || '')}</div></div><p class="muted small" data-check-hint hidden></p>`;
  }
  function syncGroupHost(form) {
    const ids = new FormData(form).getAll('botIds'), slot = form.querySelector('[data-host-field]'), now = form.elements.hostId.value;
    slot.innerHTML = settingRow('主持人', '負責開場分派、收斂討論和總結', dropdown('hostId', ids.includes(now) ? now : '', hostOptions(ids)));
  }
  // #96③: with many Bots the member list has a search box; the list itself does not scroll inside the window.
  function filterGroupMembers(input) {
    const q = input.value.trim().toLowerCase(), box = input.closest('form').querySelector('.member-pick');
    let shown = 0;
    box.querySelectorAll('.member-switch').forEach(row => { row.hidden = !!q && !row.dataset.find.includes(q); shown += !row.hidden; });
    box.querySelector('[data-member-none]').hidden = shown > 0;
  }
  document.addEventListener('keydown', e => { if (e.key === 'Enter' && 'memberSearch' in (e.target.dataset || {})) e.preventDefault(); });  // Enter does not create the group
  // What the form shows under the settings: why 自動 cannot be saved yet, and a hint when every member is the same vendor (#218).
  const botFamily = b => { const p = b.provider || state.data.settings.provider || ''; return p === 'auto' ? '' : (state.providers || []).find(x => x.id === p)?.kind || p; };
  function groupFormNote(form, saving = false) {
    const ids = new FormData(form).getAll('botIds'), mode = form.elements.mode?.value, host = form.elements.hostId?.value;
    const members = ids.map(id => state.data.bots.find(b => b.id === id)).filter(Boolean);
    form.querySelector('[data-member-count]').textContent = `已選 ${members.length} 位`;
    const wrongCount = members.length < 2 ? `群組要 2–10 位成員，目前選了 ${members.length} 位，請在下面再選。` : members.length > 10 ? `群組最多 10 位成員，目前選了 ${members.length} 位，請在下面取消幾位。` : '';
    if (saving) form.dataset.tried = '1';  // said once 建立 or 儲存 was pressed, not on a form just opened
    const problem = form.dataset.tried && wrongCount ? wrongCount : form.elements.checkMode?.value === 'pick' && !form.elements.checkerId?.value ? '「指定查核員」要選一位查核員，或改用其他驗收方式。' : mode !== 'auto' ? '' : !host ? '「自動」要由主持人拆工作、派給成員：請在「主持人」選一位成員，或改用其他討論方式。' : members.length < 2 ? '「自動」至少要 2 位成員，請再選一位。' : '';
    const families = members.map(botFamily), one = members.length >= 2 && families.every(f => f && f === families[0]);
    const el = form.querySelector('[data-group-problem]'), hint = form.querySelector('[data-group-hint]');
    if (el) { el.textContent = problem; el.hidden = !problem; }
    const unchecked = form.elements.checkMode?.value === 'none';
    const words = [one && mode === 'auto' && !unchecked ? `成員都是 ${providerShort(families[0])}，沒有跨家驗收：結果要你自己看，或加一位別家的 Bot。` : '', mode === 'auto' && unchecked ? '成員交出後就算完成，不另外驗收，結果要你自己看；說交了卻找不到的檔案，仍會請它補存。' : mode === 'auto' && form.elements.checkMode?.value !== 'pick' ? '「自動」討論方式會另外請別家成員驗收每一項工作；「驗收方式」只有「不驗收」和「指定查核員」會影響它。' : '', splitNoHost(form, mode, host, members)].filter(Boolean).join(' ');
    if (hint) { hint.textContent = words; hint.hidden = !words; }
    const check = form.querySelector('[data-check-hint]'), said = mode === 'auto' ? '' : checkHint(form, ids, host || '');
    if (check) { check.textContent = said; check.hidden = !said; }
    return !problem;
  }
  // #332③: 主持人分工 with no host still runs; the first member (not the 查核員) hands out the work and merges, as groups.py does.
  function splitNoHost(form, mode, host, members) {
    if (!(mode === 'split' && !host) || members.length < 2) return '';
    const cm = form.elements.checkMode?.value, ids = members.map(b => b.id), picked = form.elements.checkerId?.value;  // the 查核員 as checkorder.py picks it
    const checker = cm === 'pick' && ids.includes(picked) ? picked : ['auto', 'same', 'pick'].includes(cm) ? autoChecker(ids, '', cm === 'same') : '';
    const lead = members.find(b => b.id !== checker) || members[0], known = ['auto', 'same', 'pick', 'none'].includes(cm);  // 照名稱判斷 (an older group): worked out on the Mac
    return `「主持人分工」沒有設主持人：這次會由${known ? `「${lead.name}」` : '第一位不是查核員的成員'}分工和合併。要指定誰來分工，請在「主持人」選一位。`;
  }
  // Under the message box while a discussion runs: who is answering now (#379: no 預計回覆次數 any more).
  const groupWaitLine = g => g.status === 'running' ? `<div class="group-estimate" id="group-estimate" role="status">${esc(groupWaitText(g))}</div>` : '';
  // While it runs (#95, #203③): who is answering now and how far this ask is, e.g. 「正在等 研究助手 發言（2／3）」. The count is
  // the members who have answered or are answering since the user's last message; once everyone has spoken it is left out.
  function groupWaitText(g) {
    const messages = groupMsgs(g), asked = messages.map(m => m.role === 'user' && !m.interjected).lastIndexOf(true);
    const since = messages.slice(asked + 1).filter(m => m.role === 'assistant' && !m.checkOf), now = since.filter(m => m.status === 'running');
    if (!now.length) return '';
    const names = [...new Set(now.map(m => state.data.bots.find(b => b.id === m.botId)?.name).filter(Boolean))];
    if (!names.length) return '';
    const total = groupMembers(g).length, done = new Set(since.filter(m => m.status !== 'running' && m.content).map(m => m.botId));
    const n = new Set([...done, ...now.map(m => m.botId)]).size;
    return `正在等 ${names.join('、')} 發言` + (total > 1 && done.size < total && n <= total ? `（${n}／${total}）` : '');
  }

  function groupRunBar(g) {
    if (g.status === 'running' || !g.paused) return '';
    if (g.paused.why) return `<div class="group-bar"><span>討論先停在這裡，等主持人有空再往下做。</span><button type="button" class="secondary small-btn" data-action="group-discard">結束</button><button type="button" class="primary small-btn" data-action="group-continue">繼續</button></div>`;
    return `<div class="group-bar"><span>這次詢問已達 ${esc(String(g.turnLimit || 4))} 回合上限，討論還沒結束。按「繼續」再進行 ${esc(String(g.turnLimit || 4))} 回合。</span><button type="button" class="secondary small-btn" data-action="group-discard">結束</button><button type="button" class="primary small-btn" data-action="group-continue">繼續</button></div>`;
  }

  const CARD_PARTS = [['conclusion', '結論'], ['decisions', '需要你決定'], ['actions', '待辦'], ['questions', '仍有疑問'], ['undone', '還沒做完']];
  // #146: what the closing said is not done yet, one a line (a line set in under another belongs to it)
  const undoneItems = m => String(m.card?.undone || '').split('\n').filter(x => /^\S/.test(x)).map(x => x.replace(/^(?:[-*+•]|\d+[.)、])\s*/, '').trim()).filter(Boolean);
  function undoneOpen(g, m) {  // only the last summary, with no message after it (Zook's own notes aside) and nothing running
    if (!g || groupMembers(g).length < 2 || g.status === 'running' || g.paused || g.taskRun?.status === 'running' || (state.sending || []).some(s => s.where === g.id)) return [];
    const all = groupMsgs(g), at = all.findIndex(x => x.id === m.id);
    const items = undoneItems(m), ask = undoneAsk(items);  // a 繼續做 whose replies all failed can be pressed again
    const tried = x => x.role === 'system' || (x.role === 'user' ? x.content === ask : x.status === 'failed' && !x.content);
    return at < 0 || !all.slice(at + 1).every(tried) ? [] : items;
  }
  const undoneAsk = items => '@所有人 請把還沒做完的項目做完：\n' + items.map(x => '- ' + x).join('\n');  // the whole group takes it by its 討論方式, also when an item names a member
  const cardText = card => [card.body, ...CARD_PARTS.filter(([k]) => card[k]).map(([k, name]) => `【${name}】\n${card[k]}`)].filter(Boolean).join('\n\n');
  function groupCardView(m) {
    const left = undoneOpen(activeGroup(), m);
    return `<div class="group-card">${m.card.body ? `<section><div class="md">${markdown(m.card.body)}</div></section>` : ''}${CARD_PARTS.filter(([k]) => m.card[k]).map(([k, name]) => `<section><h4>${name}</h4><div class="md">${markdown(m.card[k])}</div></section>`).join('')}${left.length ? `<div class="group-bar"><span>還有 ${left.length} 項沒做完。</span><button type="button" class="primary small-btn" data-action="group-undone" data-id="${esc(m.id)}">繼續做</button></div>` : ''}<div class="group-card-actions"><button type="button" class="link" data-action="card-copy" data-id="${esc(m.id)}">複製</button></div></div>`;
  }
  // A running discussion is read again every few seconds, even if its own polling stopped early (a dropped request).
  const groupNeedsPoll = g => g.status === 'running';
  setInterval(() => {
    const g = state.data && state.page === 'chat' && state.groupId ? activeGroup() : null;
    if (g && !state.groupPollers[g.id] && groupNeedsPoll(g)) pollGroup(g.id);
  }, 2500);

  // 檔案 tab of the group's detail panel.
  const PREVIEWABLE = ['image', 'pdf', 'office', 'text', 'markdown', 'html'];  // #340: the group's 檔案 page previews like the chat's file cards
  const fileSize = n => n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : (n / 1048576).toFixed(1) + ' MB';
  async function loadGroupFiles(g) {
    try { state.groupFiles[g.id] = (await api('groups/' + encodeURIComponent(g.id) + '/files')).files; }
    catch (error) { state.groupFiles[g.id] = []; toast(error.message); }
    render(true);
  }
  function groupFilesTab(g) {
    const files = state.groupFiles[g.id];
    if (!files) { setTimeout(() => loadGroupFiles(g), 0); return '<div class="detail-empty">正在讀取檔案…</div>'; }
    const base = '/api/groups/' + encodeURIComponent(g.id) + '/files/';
    const note = state.groupFileNote?.[g.id];
    return `<div class="group-files"><button type="button" class="secondary" data-action="group-file-pick">＋ 上傳檔案</button><input type="file" id="group-file-input" multiple hidden>${note ? `<div class="group-file-note${note.failed.length ? ' has-failed' : ''}" role="status"><span>${esc(note.failed.length ? `${note.ok ? `已上傳 ${note.ok} 個；` : ''}${note.failed.length} 個沒有上傳：` : fileSummary(note.ok, []))}</span>${note.failed.length ? `<ul>${note.failed.map(x => `<li><strong title="${esc(x.name)}">${esc(midName(x.name))}</strong>：${esc(x.reason)}</li>`).join('')}</ul>` : ''}</div>` : ''}${note?.notes?.length ? `<div class="group-file-note" role="status">${esc(note.notes.join('。'))}</div>` : ''}${files.length ? files.map(f => `<div class="group-file"><span class="group-file-icon" aria-hidden="true">${fileIcon(f.name)}</span>${PREVIEWABLE.includes(f.kind) ? `<button type="button" class="group-file-name" data-group-file="${esc(f.name)}" data-group="${esc(g.id)}" title="預覽 ${esc(f.name)}">` : `<span class="group-file-name" title="${esc(f.name)}">`}<strong title="${esc(f.name)}">${esc(midName(f.name, 40))}</strong><small>${esc([fileSize(f.size), f.by].filter(Boolean).join(' · '))}</small>${PREVIEWABLE.includes(f.kind) ? '</button>' : '</span>'}${PREVIEWABLE.includes(f.kind) ? `<button type="button" class="link" data-group-file="${esc(f.name)}" data-group="${esc(g.id)}" title="預覽 ${esc(f.name)}">預覽</button>` : ''}<a class="link" href="${base}${encodeURIComponent(f.name)}" download="${esc(f.name)}" title="下載 ${esc(f.name)}">下載</a><button type="button" class="link danger" data-action="group-file-delete" data-id="${esc(f.name)}">刪除</button></div>`).join('') : '<div class="detail-empty">還沒有檔案。成員都能讀取和存入。</div>'}<small class="muted">單檔 20 MB，每個群組 200 MB。${ATTACH_HINT}</small></div>`;
  }
  // Several files at once (#150): each one is tried, a bad one is skipped, and the end says which went in and which did not, and why.
  async function uploadGroupFiles(g, list) {
    const ok = [], failed = [], odd = [], notes = [], had = new Set((state.groupFiles[g.id] || []).map(x => x.name));
    state.groupFileNote = state.groupFileNote || {};
    for (const f of list) {
      try {
        const res = await fetch('/api/groups/' + encodeURIComponent(g.id) + '/files', {method: 'POST', headers: {'X-File-Name': encodeURIComponent(f.name), 'Content-Type': 'application/octet-stream'}, body: f});
        if (res.ok) {
          const saved = (await res.json().catch(() => ({}))).name; ok.push(f.name);
          if (saved && saved !== f.name) notes.push(`${midName(f.name)} 存成「${midName(saved)}」${had.has(f.name) ? '（群組裡已有同名檔）' : ''}`);
          if (UNREADABLE.test(f.name)) odd.push(f.name);
          had.add(saved || f.name); continue;
        }
        failed.push({name: f.name, reason: (await res.json().catch(() => ({}))).error || '上傳失敗'});
      } catch (e) { failed.push({name: f.name, reason: '連不上 Zook，沒有上傳'}); }
    }
    if (odd.length) notes.push(unreadableNote(odd));
    state.groupFileNote[g.id] = {ok: ok.length, failed, notes};
    toast([fileSummary(ok.length, failed), ...notes].join('。'));
    await loadGroupFiles(g);
  }
  // One summary for several files, used by the group's files and the message box alike: 「已上傳 2 個；1 個沒有上傳：空檔.txt（檔案是空的）」.
  function fileSummary(ok, failed, verb = '上傳') {
    const done = ok ? `已${verb} ${ok} 個` : `沒有${verb}任何檔案`;
    if (!failed.length) return done;
    return `${done}；${failed.length} 個沒有${verb}：` + failed.map(x => `${midName(x.name)}（${String(x.reason).replace(/[。.]+$/, '')}）`).join('、');
  }
  // A long file name shortened in the middle, so its end and extension still show (報告⋯⋯第三季.xlsx).
  function midName(name, max = 32) {
    const s = String(name || ''); if ([...s].length <= max) return s;
    const chars = [...s], dot = s.lastIndexOf('.'), ext = dot > 0 && s.length - dot <= 10 ? [...s.slice(dot)].length : 0, tail = Math.min(ext + 6, max - 6);
    return chars.slice(0, max - tail - 1).join('') + '…' + chars.slice(-tail).join('');
  }

  // A member's own window on a group discussion: for each time it spoke, what it looked up and which Skills it used on the way,
  // and then the conclusion it put into the group. The group itself only shows the conclusions.
  // Every time the member spoke comes from the Mac (the page may hold only the newest part of the discussion); it is asked for
  // again whenever the discussion has moved on.
  state.memberTurns = state.memberTurns || {};
  async function loadMemberTurns(g, b, older) {
    const key = g.id + ':' + b.id, had = state.memberTurns[key], busy = state.memberLoading = state.memberLoading || {};
    if (busy[key]) return;
    busy[key] = true;
    try {
      const first = older && had?.turns[0];
      const out = await api(`groups/${encodeURIComponent(g.id)}/messages?member=${encodeURIComponent(b.id)}${first ? '&before=' + encodeURIComponent(first.id) : ''}`);
      state.memberTurns[key] = first ? {turns: out.turns.concat(had.turns), more: out.more, mark: had.mark} : {turns: out.turns, more: out.more, mark: memberMark(g)};
    } catch (err) { toast(err.message); state.memberTurns[key] = Object.assign(had || {turns: [], more: false}, {mark: memberMark(g)}); }  // not asked again until the discussion moves on
    delete busy[key];
    render(true);
  }
  const memberMark = g => { const last = (g.messages || []).slice(-1)[0]; return [g.status, last?.id, last?.status, (g.messages || []).length + (g.olderCount || 0)].join('|'); };
  document.addEventListener('click', e => { const el = e.target.closest?.('[data-member-older]'); if (el && state.memberWork) { const g = state.data.groups.find(x => x.id === state.memberWork.group), b = state.data.bots.find(x => x.id === state.memberWork.bot); if (g && b) loadMemberTurns(g, b, true); } });
  // Everything one member did for one turn, in order: Skills, connectors, tools, pages and files it looked at.
  function workSteps(calls, running) {
    return `<ol class="work-list">${calls.slice(0, 200).map(c => { let [cls, label] = callStatus(c); if ((cls === 'wait' || cls === 'run') && !running) [cls, label] = ['bad', '已中斷']; return `<li class="tool-event ${cls}" title="${esc(label + (c.name === 'native_command' && c.arguments?.summary ? '：' + c.arguments.summary : ''))}"><span class="ev-dot ${cls}" role="img" aria-label="${esc(label)}"></span><span class="ev-text">${esc(describeCall(c))}${evNote(cls, label)}</span></li>`; }).join('')}</ol>`;
  }
  function memberWork(b, g) {
    const jobs = {}; for (const j of Object.values(state.jobDetails)) if (j.groupId === g.id && j.botId === b.id) jobs[j.messageId] = j;
    const got = state.memberTurns[g.id + ':' + b.id];
    if (!got || got.mark !== memberMark(g)) setTimeout(() => loadMemberTurns(g, b), 0);
    const said = got?.turns || [];
    const turns = said.map(m => {
      const job = jobs[m.id], calls = (job?.status === 'running' ? job.toolCalls : m.work?.calls || job?.toolCalls) || [], thinking = m.work?.thinking || [], q = m.asked;
      const steps = calls.length ? `<details class="work-steps"><summary>做了 ${calls.length} 步</summary>${workSteps(calls, m.status === 'running')}</details>` : `<div class="work-none">${m.status === 'running' ? '正在進行，用到的工具會陸續出現在這裡。' : m.work || (job && !job.slim) ? '這次沒有使用 Skill、連接器或工具，也沒有查資料，直接回覆。' : '這次的過程紀錄已經整理掉了（只保留最近的回覆）。'}</div>`;
      const thought = thinking.length ? `<details class="work-thinking"><summary>思考過程</summary>${thinking.map(t => `<p>${esc(t)}</p>`).join('')}</details>` : '';
      const end = m.status === 'running' ? '<div class="bubble">正在進行…</div>' : m.content ? `<div class="bubble md">${markdown(hidePrivatePaths(hideInnerPaths(m.content), g.messages))}</div>` : `<div class="bubble">${esc(m.status === 'cancelled' ? '已停止' : '沒有回覆')}</div>`;
      return `<div class="date">${esc(formatDate(m.createdAt))}</div>${q ? `<div class="work-ask"><span>${esc(q.author || '你')} 在群組說</span>${esc(String(q.content || '').slice(0, 300))}</div>` : ''}<div class="work-turn"><div class="work-label">過程（Skill、連接器、工具、查了什麼、做了什麼）</div>${m.status === 'running' && job?.status === 'running' ? memberLiveBox(job) : ''}${steps}${thought}<div class="work-label">想完後在群組的回應</div><div class="message assistant">${avatar(b)}${end}</div></div>`;
    }).join('');
    return `<main class="main"><header class="main-header"><button class="bot-pill" data-action="edit-bot">${avatar(b)}${esc(b.name)} <span class="muted">⌄</span></button><div class="header-actions"><button class="text-btn" data-member-work="" data-back="group" data-group="${esc(g.id)}">‹ 回到群組</button><button class="text-btn" data-action="chats" title="所有對話">☰ 群組：${esc(g.name)}</button><button class="text-btn" data-member-work="">和 ${esc(b.name)} 的對話</button>${!state.detailOpen ? '<button class="text-btn" data-action="toggle-detail">顯示詳情</button>' : ''}</div></header><div class="conversation" id="conversation"><div class="conversation-inner"><div class="work-head">${esc(b.name)} 在「${esc(g.name)}」的工作過程<small>每次發言前用了哪些 Skill、連接器和工具，查了什麼、做了什麼、怎麼想的；群組裡只放想完後的回應。</small></div>${got?.more ? '<div class="older-bar"><button class="link" data-member-older="1">載入更早的發言</button></div>' : ''}${turns || `<div class="detail-empty">${got ? '他還沒有在這個討論中發言。' : '正在讀取…'}</div>`}</div></div></main>${state.detailOpen ? detail(b) : ''}`;
  }
  document.addEventListener('click', e => {
    const row = e.target.closest('[data-member-work]');
    if (!row) return;
    const bot = row.dataset.memberWork, group = row.dataset.group;
    if (row.dataset.closeModal) closeModal();
    if (bot) { state.memberWork = {bot, group}; state.groupId = null; state.selected = bot; state.page = 'chat'; }
    else { state.memberWork = null; if (row.dataset.back === 'group' && group) { state.groupId = group; state.page = 'chat'; } }
    render();
  });

  // #223①: a group with nothing in it yet says what happens when you send, in the way it is set to discuss.
  function groupEmptyView(g) {
    const mode = currentGroupMode(g), opt = GROUP_MODE_OPTIONS.find(o => o.id === mode) || GROUP_MODE_OPTIONS[0];
    const host = groupMembers(g).find(b => b.id === groupHostId(g)), hostName = host ? host.name : '主持人';
    const steps = mode === 'auto' ? [
      '在下方說出要完成的事，例如「整理這三份報價，做成一張比較表」。',
      `${esc(hostName)} 會把工作拆成幾項，列在對話裡的「任務板」：每項寫明誰負責、做到哪裡，最上面的「下一步」會說要不要你做什麼。`,
      '工作排好後，要你按「照這個做」才會開始；不想做就按「不要，停止」。',
      `成員各自做，${checkModeOf(g) === 'none' ? '交出後就算完成，不另外驗收' : '交出後由別家的模型驗收'}；全部完成後主持人整理結果。`
    ] : [
      `目前的討論方式是「${esc(opt.name)}」：${esc(opt.hint)}。`,
      host ? `主持人是 ${esc(host.name)}，負責開場分派、收斂討論和總結。` : '沒有設主持人：按上方群組名稱可以指定一位。',
      '直接發訊息就會開始；用 @ 可以只問某位成員。'
    ];
    return `<div class="empty-chat">${avatarStack(g, 'hero')}<h1>${esc(g.name)}</h1><ol class="group-howto">${steps.map(s => `<li>${s}</li>`).join('')}</ol></div>`;
  }
  // #132②: the member list says the access in a few words; the full sentence is in the tooltip.
  const memberAccess = b => b.provider !== 'auto' && gatedCli(b.provider) && b.gateFull ? '整台 Mac（危險動作先問你）' : permText(b);
