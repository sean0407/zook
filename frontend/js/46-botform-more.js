  // G49–G52 (#324 #309①⑤ #196 #333 #281③): what the Bot form still left unsaid.

  // A new Bot whose name another Bot has: the first press says so beside the button, a second press makes it anyway (#309①).
  function sameNameAgain(form, name) {
    const taken = (state.data.bots || []).some(x => String(x.name || '').trim() === name);
    if (!taken || form.dataset.sameName === name) return false;
    form.dataset.sameName = name;
    formNote(form, `已經有一個叫「${name}」的 Bot。再按一次「建立 Bot」照樣建立，或換個名字。`, 'same');
    return true;
  }

  // 自動配 hides 備用模型: the reason takes its place. Both rows go to 設定 → 模型 for the order every Bot follows (#324②⑤).
  function polishBotFormMore(form, b = {}) {
    const fixed = form.querySelector('[data-fixed-model]');
    if (fixed) {
      const why = document.createElement('div');
      why.dataset.autoFallback = ''; why.hidden = !fixed.hidden;
      why.innerHTML = settingRow('備用模型', '選「自動配」時，建立後才知道用哪一家，所以先跟著預設的備用順序；建立後可以在「編輯 Bot」改。' + FALLBACK_LINK, '');
      fixed.after(why);
      fixed.querySelector('.setting-copy')?.insertAdjacentHTML('beforeend', `<small class="muted">${FALLBACK_LINK}</small>`);
    }
  }
  const FALLBACK_LINK = '預設順序在「設定 → 模型」。<button type="button" class="link" data-action="fallback-settings">前往設定</button>';

  document.addEventListener('input', e => {
    const form = e.target.closest?.('#bot-form');
    if (!form) return;
    if (e.target.name === 'name' && form.dataset.sameName && form.dataset.sameName !== e.target.value.trim()) { delete form.dataset.sameName; if (form.querySelector('.form-need')?.dataset.kind === 'same') formNote(form, ''); }
  });
  document.addEventListener('click', async e => {
    const el = e.target.closest?.('[data-action="fallback-settings"]');
    if (!el) return;
    e.preventDefault();
    if ($('#bot-form') && !(await leaveModalForm())) return;  // the Bot form with changes asks first (#297)
    if ($('#bot-form')) closeModal();
    await loadPage('settings');
    const slot = document.querySelector('[data-fallback-slot]');
    slot?.closest('.setting-row')?.scrollIntoView({block: 'center'});
    slot?.closest('.dd')?.querySelector('button')?.focus({preventScroll: true});
  });

  // 長任務 and 先規劃 as switches in 更多選項 (#196), next to the 思考強度 menu; typing /goal or /plan still works.
  function longPlanRows() {
    if (activeGroup() || !state.selected) return '';
    const id = state.selected, planOk = planSupported();  // #246: from the CLI table (a Cursor Bot can plan, though its level is in the model name)
    return settingRow('長任務', '下一則訊息最長可以跑 4 小時，結束時通知你', toggle('data-long', state.long[id], '長任務'))
      + settingRow('先規劃', planOk ? '下一則訊息只請 Bot 提出計畫，不動手' : '這個 Bot 的模型不支援先規劃', toggle('data-plan' + (planOk ? '' : ' disabled'), planOk && state.plan[id], '先規劃'));
  }

  // The CLI's own sign-in by its name (the email it signed in with, before the @ so the menu stays short), so the main account is
  // not only 「預設」 (#281③ #333⑥). The 各模型使用量 page shows the whole address.
  const mainAccountName = id => { const p = (state.accounts?.providers || []).find(p => p.id === id); return p && defaultOf(p) ? defaultOf(p).name : String(p?.email || '').split('@')[0]; };  // or the 預設 set on its card (#386)
