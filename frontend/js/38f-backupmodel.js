  // #425: each backup in 備用模型 (設定 and a Bot's own) has a model menu next to its CLI, from that CLI's own list (loadModels).
  // None chosen: as the Mac runs it (provider_chain): Sonnet for Claude, always; the default model for the default CLI; else 建議的型號.
  const backupBaseModel = p => { const st = state.data.settings; return p === 'claude' ? 'sonnet' : p === (st.provider || 'codex') && st.model ? st.model : ''; };
  const backupModelOf = (p, chosen) => (chosen || {})[p] || backupBaseModel(p);
  // 「Claude · Sonnet」: a backup and the model it runs on, as the page names it.
  const backupShort = (p, chosen) => { const m = backupModelOf(p, chosen); return providerShort(p) + (m ? ' · ' + (state.modelNames?.[p]?.[m] || modelWords(m, p) || m) : ''); };
  function backupModelOptions(p, current) {
    const base = backupBaseModel(p), models = state.modelLists?.[p]?.models || [];
    const rows = [{id: p === 'claude' && current === base ? current : '', name: base ? (state.modelNames?.[p]?.[base] || modelWords(base, p) || base) + '（預設）' : '建議的型號'}, ...models.filter(m => m.id !== base).map(m => ({id: m.id, name: m.name || m.id}))];  // #457: Claude's backup is always Sonnet, so 'sonnet' chosen by name is the same line, kept as saved
    if (current && !rows.some(r => r.id === current)) rows.push({id: current, name: modelWords(current, p) || current});  // the list is not read yet, or no longer has it
    return rows;
  }
  const backupModelPick = (name, p, model) => p && !p.startsWith('__') ? `<span class="backup-model" data-backup-model="${esc(p)}">${dropdown(name, model || '', backupModelOptions(p, model), 'data-fallback-model', '備用模型')}</span>` : '';
  // Drawn again as each CLI's list comes in (loadModels); one that is open is left alone.
  function redrawBackupModels() {
    document.querySelectorAll('[data-backup-model]').forEach(box => {
      if (box.querySelector('.dd.open')) return;
      const input = box.querySelector('input[type=hidden]');
      box.outerHTML = backupModelPick(input.name, box.dataset.backupModel, input.value);
    });
  }
  document.addEventListener('change', async e => {
    const form = e.target.closest?.('#bot-form');
    if (form && e.target.name === 'fallbackChoice') {  // another CLI: its own list, starting from the model 設定 gives it, else its default (#429)
      const box = form.querySelector('[data-backup-model]'), p = e.target.value, html = backupModelPick('fallbackModel', p, (state.data.settings.fallbackModels || {})[p] || '');
      if (box) box.outerHTML = html; else e.target.closest('.dd').insertAdjacentHTML('afterend', html);
      return;
    }
    if (form || (e.target.dataset.fallbackSlot === undefined && e.target.dataset.fallbackModel === undefined)) return;
    // 設定: both slots saved together; a slot whose CLI changed starts from that CLI's default model
    const picks = [], models = {};
    document.querySelectorAll('[data-fallback-slot]').forEach(slot => {
      const p = slot.value, box = slot.closest('.setting-control').querySelector('[data-backup-model]');
      if (!p || picks.includes(p)) return;
      picks.push(p);
      if (box?.dataset.backupModel === p && box.querySelector('input').value) models[p] = box.querySelector('input').value;
    });
    // #472②: sent with the list as drawn; changed meanwhile (another Mac, by sync) it is not saved, and the page shows the new list
    const drawn = e.target.closest('[data-fallback-base]')?.dataset.fallbackBase, [fallbacks, fallbackModels] = drawn ? JSON.parse(drawn) : [];
    try {
      state.data.settings = await post('settings', {fallbacks: picks, fallbackModels: models, ...(drawn ? {fallbacksBase: {fallbacks, fallbackModels}} : {})}, 'PATCH');
      toast(picks.length ? '備用順序：' + picks.map(p => backupShort(p, models)).join(' → ') : '已關閉自動換模型');
    } catch (err) {
      if (err.changed) await showAfterFailed(err);
      else { toast(err.message); if (err.status === 409) try { await refresh(); } catch (_) {} }
    }
    render(true);
  });
