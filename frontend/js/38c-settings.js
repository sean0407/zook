
  // 設定頁 (#75, #76, #186–#188, #364): the model rows, menus drawn alike, what is saved and what is not, its own address (tabs: 38e-settingtabs.js).

  // 模型: every choice here is saved the moment it changes, like the rest of the page (#300).
  // The model row lets its note run under the whole row, so a long note never squeezes the title into one character a line (#75①, #188②).
  function modelSection(s) {
    const fallbacks = s.fallbacks || [];  // #472①: one slot for each backup (at least two), so any can be set to 不使用; one not in this Mac's list stays as it is
    return `<h2 class="settings-h">模型</h2><p class="muted small settings-note">沒有另外指定的 Bot 用這裡的 AI。改了就會存好。</p><form id="settings-form" class="setting-list"><div class="setting-row model-row"><div class="setting-copy"><strong>預設模型</strong><span>新的 Bot 和沒有另外指定的 Bot 用哪一家、哪個型號。不確定就選那一家的「建議的型號」</span></div><div class="setting-control"><input type="hidden" name="provider" value="${esc(s.provider || 'codex')}">${modelPicker(s.model || '', true)}</div></div></form><div class="setting-list" data-fallback-base="${esc(JSON.stringify([fallbacks, s.fallbackModels || {}]))}">${Array.from({length: Math.max(2, fallbacks.length)}, (_, i) => settingRow('備用 AI ' + (i + 1), i ? '另一家備用' : 'Bot 的 AI 額度用完、未登入或連不上時，依序改用這裡選的別家 AI；剩不到 20% 的排最後，API 計費或還沒確認是訂閱的不會換上，也不會換同一家的其他帳號。都選「不使用」就不換。回覆裡會註明改用哪一個', dropdown('fallback' + i, fallbacks[i] || '', [{id: '', name: '不使用'}, ...providerList().map(p => ({...p, name: p.name + troubleMark(modelTrouble(p.id, ''))})), ...(fallbacks[i] && !providerList().some(p => p.id === fallbacks[i]) ? [{id: fallbacks[i], name: providerShort(fallbacks[i])}] : [])], 'data-fallback-slot') + backupModelPick('fallbackModel' + i, fallbacks[i] || '', (s.fallbackModels || {})[fallbacks[i]]))).join('')}</div>${settingsFold('model-typed', `<div class="setting-list">${settingRow('自己輸入型號', '清單裡沒有時，輸入「預設模型」那一家的型號名稱；留空就用上面選的', '<input class="relay-input" name="modelCustom" form="settings-form" aria-label="自己輸入型號" placeholder="型號名稱" spellcheck="false">')}</div>`)}`;
  }

  // The settings page draws its two lists of choices (provider, model) like every other menu (#188⑥).
  // The real <select> stays in the form, hidden, so saving and the model list work as before; the menu mirrors it.
  function mirrorSelects(form) {
    // #220: the Bot form's model list too, so a long one has its families and a search box
    const selects = form?.id === 'settings-form' ? form.querySelectorAll('select') : form?.id === 'bot-form' && form.elements.modelSelect ? [form.elements.modelSelect] : [];
    selects.forEach(sel => {
      const options = [...sel.options].map(o => ({id: o.value, name: o.textContent, group: o.parentElement?.tagName === 'OPTGROUP' ? o.parentElement.label : ''}));
      const box = document.createElement('div');
      box.innerHTML = dropdown(sel.name + 'Menu', sel.value, options, `data-mirror-of="${esc(sel.name)}"`);
      const dd = box.firstElementChild, old = sel.parentElement.querySelector(':scope > .dd[data-mirror]'), focused = old?.contains(document.activeElement);
      dd.dataset.mirror = ''; dd.querySelector('.dd-btn').disabled = sel.disabled;
      if (old?.classList.contains('open')) {  // the list arrived while it is open: new choices in place, the menu stays open
        old.querySelector('.dd-menu').innerHTML = dd.querySelector('.dd-menu').innerHTML;
        old.querySelector('.dd-label').textContent = dd.querySelector('.dd-label').textContent;
        old.querySelector('input[type=hidden]').value = dd.querySelector('input[type=hidden]').value; old.querySelector('.dd-btn').disabled = sel.disabled;
        sel.hidden = true; return;
      }
      if (old) old.replaceWith(dd); else sel.after(dd);
      sel.hidden = true;
      if (focused) dd.querySelector('.dd-btn').focus({preventScroll: true});
    });
  }
  document.addEventListener('change', e => {
    const of = e.target.dataset?.mirrorOf;
    if (!of) return;
    const sel = e.target.closest('form')?.elements[of];
    if (!sel || sel.value === e.target.value) return;
    sel.value = e.target.value;
    sel.dispatchEvent(new Event('change', {bubbles: true}));
  });

  // 改了就存 (#300): 預設模型 saves as it changes; a typed model name (#391: under 進階) and 自訂指示 once typing pauses, or on leaving the box.
  async function saveModelSettings(form) {
    const st = state.data.settings, provider = form.elements.provider.value || 'codex', model = form.elements.modelCustom?.value.trim() || form.elements.model.value || '';
    if (provider === (st.provider || 'codex') && model === (st.model || '')) return;
    await autoSave('預設模型', {provider, model});
  }
  // Saves in a row: only the last answer is kept and marked, so one that comes back late cannot put back an older value or mark the wrong row.
  async function autoSave(title, change) {
    const seq = autoSave.seq = (autoSave.seq || 0) + 1;
    lastChanged = null;
    try {
      const out = await post('settings', change, 'PATCH');
      if (seq !== autoSave.seq) return 'late';  // saved, but a later answer is the one to show
      state.data.settings = out; state.savedFlash = {title, at: Date.now()}; setTimeout(showSavedFlash);
      return true;
    } catch (err) { if (err.status === 409 && 'rulesBase' in change) return 'changed'; if (seq === autoSave.seq) toast(err.message); return false; }
  }
  // One save at a time: the next one starts from what this one saved, so a change that is not from here is never taken for our own.
  async function saveRules(box) {
    clearTimeout(saveRules.timer);
    if (saveRules.busy) { saveRules.next = box; return; }
    const value = box.value;
    if (value.trim() === (state.data.settings.rules || '')) { state.rulesDraft = null; return; }
    saveRules.busy = true; saveRules.next = null;
    try {
      const done = await autoSave('自訂指示', {rules: value, rulesBase: state.rulesBase ?? (state.data.settings.rules || '')});
      if (done === 'changed') saveRules.next = await rulesElsewhere() ? $('#rules-form textarea') || {value: state.rulesDraft || ''} : null;
      else if (done) {
        state.rulesBase = state.data.settings.rules = value.trim();
        if (box.value === value) state.rulesDraft = null;
      }
    } finally { saveRules.busy = false; }
    if (saveRules.next) return saveRules(saveRules.next);
  }
  // 自訂指示 were changed elsewhere while they were typed here: the person says which to keep, and what was typed can still be brought back.
  // Closing the question without choosing changes nothing: what was typed stays in the box, not saved. True: save what was typed.
  async function rulesElsewhere() {
    try {
      const now = (await api('state')).settings.rules || '';
      const mine = await ask({title: '自訂指示已在別處改過', lines: ['另一台 Mac 或另一個視窗剛改過，你這次打的還沒有存。', '別處的內容：' + (now.length > 200 ? now.slice(0, 200) + '…' : now || '（空白）')], ok: '改存我打的', keep: '用別處的內容', danger: false});
      if (mine === null) { toast('你打的還沒有存，先留在輸入框裡'); return false; }
      state.data.settings.rules = state.rulesBase = now;
      if (mine) return true;
      const box = $('#rules-form textarea'), typed = box?.value ?? state.rulesDraft;
      state.rulesDraft = null; if (box) box.value = now;
      toast('已改用別處的內容', 10000, {label: '改存我打的', run: () => { state.rulesDraft = typed; keepRulesDraft(); saveRules({value: typed}); }});
    } catch (err) { toast(err.message); }
    return false;
  }
  const soon = (fn, ms) => { clearTimeout(soon.timer); soon.timer = setTimeout(fn, ms); };
  document.addEventListener('change', e => {
    const form = e.target.closest?.('#settings-form');
    if (!form || e.target.dataset?.mirrorOf) return;
    setTimeout(() => saveModelSettings(form));  // after 50-forms.js has put the choice into the form
  });
  document.addEventListener('input', e => {
    if (e.target.name === 'modelCustom' && e.target.form?.id === 'settings-form') soon(() => saveModelSettings(e.target.form), 900);
    if (e.target.name === 'rules' && e.target.closest('#rules-form')) { if (state.rulesDraft == null) state.rulesBase = state.data.settings.rules || ''; state.rulesDraft = e.target.value; clearTimeout(saveRules.timer); saveRules.timer = setTimeout(() => saveRules(e.target), 900); }
  });
  document.addEventListener('focusout', e => { if (e.target.name === 'rules' && e.target.closest?.('#rules-form')) saveRules(e.target); });
  // Typing that has not been saved yet survives the page being drawn again.
  function keepRulesDraft() { const box = $('#rules-form textarea'); if (box && state.rulesDraft != null && box.value !== state.rulesDraft) box.value = state.rulesDraft; }

  // 已儲存: a setting saved the moment it changes says so beside its name for a moment (#187①).
  let lastChanged = null;
  const rowTitle = row => { const strong = row?.querySelector('.setting-copy strong'); return strong ? [...strong.childNodes].filter(n => !n.classList?.contains('saved-flash')).map(n => n.textContent).join('') : ''; };
  document.addEventListener('change', e => {
    if (state.page !== 'settings') return;
    const row = e.target.closest?.('.setting-row');
    if (row?.closest('#settings-form')) return;  // named by saveModelSettings
    const title = rowTitle(row);
    if (title) lastChanged = {title, at: Date.now()};
  }, true);
  function settingFailed() { lastChanged = null; }
  function settingSaved() {
    if (state.page !== 'settings' || !lastChanged || Date.now() - lastChanged.at > 15000) return;
    state.savedFlash = {title: lastChanged.title, at: Date.now()};
    lastChanged = null;
    setTimeout(showSavedFlash);
  }
  function showSavedFlash() {
    const f = state.savedFlash, left = f ? 2500 - (Date.now() - f.at) : 0;
    document.querySelectorAll('.saved-flash').forEach(x => x.remove());
    if (!f || left <= 0 || state.page !== 'settings') return;
    const row = [...document.querySelectorAll('.page .setting-row')].find(x => rowTitle(x) === f.title);
    const spot = row ? row.querySelector('.setting-copy strong') : [...document.querySelectorAll('[data-saved-for]')].find(x => x.dataset.savedFor === f.title);
    if (!spot) return;
    spot.insertAdjacentHTML('beforeend', '<em class="saved-flash" role="status">✓ 已儲存</em>');
    clearTimeout(showSavedFlash.timer);
    showSavedFlash.timer = setTimeout(() => document.querySelectorAll('.saved-flash').forEach(x => x.remove()), left);
  }

  // Each page has its own address (#settings, #schedules …), so reloading stays there (#188④, #76④, #168③); a conversation has none.
  // 設定's tabs too (#settings/model). 記憶 is in 設定 → 個人化 now (#364): an old #memory opens it there.
  const PAGE_HASHES = ['settings', 'schedules', 'usage', 'skills', 'mcp', 'plugins', 'knowledge', 'activity', 'help'];
  function pageFromHash(hash) {
    const [page, tab] = String(hash || '').replace(/^#/, '').split('/');
    if (page === 'memory') return {page: 'settings', tab: 'personal'};
    return PAGE_HASHES.includes(page) ? {page, tab: page === 'settings' ? tab || '' : ''} : null;
  }
  function syncSettingsHash() {
    const want = PAGE_HASHES.includes(state.page) ? '#' + state.page + (state.page === 'settings' && settingsTab() !== 'general' ? '/' + settingsTab() : '') : '', has = pageFromHash(location.hash) ? location.hash : '';
    try {
      if (want && want !== has) history.replaceState(null, '', want);
      else if (!want && has) history.replaceState(null, '', location.pathname + location.search);
    } catch (_) {}
  }

  function settingsAfterRender() {
    if (!state.data) return;
    syncSettingsHash();
    if (state.page !== 'settings') return;
    mirrorSelects($('#settings-form'));
    keepRulesDraft();
    showSavedFlash();
  }

  // Keyboard: 「跳到頁面內容」 skips the sidebar (#188⑤).
  document.addEventListener('click', e => {
    if (!e.target.closest?.('[data-skip]')) return;
    const inner = $('.page-inner');
    const first = inner?.querySelector('button:not([disabled]), [href], input:not([type=hidden]):not([hidden]), textarea');
    first?.focus();
  });
  // A switch or menu that was just used keeps the keyboard when the page is drawn again, instead of it going back to the top.
  function focusedControl() {
    const a = document.activeElement;
    if (!a || a === document.body) return null;
    const dd = a.closest?.('.dd');
    if (dd) { const name = dd.querySelector('input[type=hidden]')?.name; return name ? {dd: name} : null; }
    if (a.matches?.('.switch') && a.getAttribute('aria-label')) return {sw: a.getAttribute('aria-label')};
    return null;
  }
  function restoreControlFocus(k) {
    if (!k || (document.activeElement && document.activeElement !== document.body)) return;
    const el = k.dd ? [...document.querySelectorAll('.dd > input[type=hidden]')].find(i => i.name === k.dd)?.closest('.dd').querySelector('.dd-btn')
      : [...document.querySelectorAll('.switch')].find(x => x.getAttribute('aria-label') === k.sw);
    el?.focus({preventScroll: true});
  }
