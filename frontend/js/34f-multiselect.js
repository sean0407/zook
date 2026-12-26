  // #366 (user 2026-11-30, like Grok): several Bots in the sidebar can be picked at once. Shift picks from the last pick to this one
  // (the first Shift pick, with nothing to start from, picks only that one; Shift on a picked one takes it away); Cmd (Ctrl on
  // Windows) adds or takes away one. Right-click on a picked Bot then works on all of them; on any other Bot, on that one only.
  // A plain click or Esc drops the picks. Groups have a list of their own and are not picked this way.
  state.multi = {ids: [], anchor: null};

  // The new picks after a Shift ('shift') or Cmd ('cmd') click on id; order is the Bot rows as the sidebar shows them.
  function multiPick(sel, order, id, how) {
    const ids = new Set(sel.ids);
    if (ids.has(id)) { ids.delete(id); return {ids: order.filter(x => ids.has(x)), anchor: id}; }
    if (how === 'shift' && sel.anchor && order.includes(sel.anchor) && order.includes(id)) {
      const [a, b] = [order.indexOf(sel.anchor), order.indexOf(id)].sort((x, y) => x - y);
      order.slice(a, b + 1).forEach(x => ids.add(x));
    } else ids.add(id);
    return {ids: order.filter(x => ids.has(x)), anchor: id};
  }
  // The Bots with the change made to those in ids; order kept, so the sidebar's arrangement can be saved in one go.
  const changedBots = (bots, ids, change) => bots.map(b => ids.includes(b.id) ? {...b, ...change} : b);
  // What the right-click menu offers for these Bots: several get only what makes sense for all of them at once.
  function multiMenu(ids, bots, sections) {
    const many = ids.length > 1, what = many ? ids.length + ' 個 Bot' : '', chosen = bots.filter(b => ids.includes(b.id));
    const allPinned = chosen.length && chosen.every(b => b.pinned);
    const items = [];
    if (!many) items.push({label: '編輯設定…', run: 'edit'});
    items.push({label: (allPinned ? '取消釘選' : '釘選') + (many ? ' ' + what : ''), run: allPinned ? 'unpin' : 'pin'});
    items.push({head: true, label: many ? '將 ' + what + ' 移至' : '移至'});
    sections.forEach(s => items.push({label: s, run: 'move', section: s, off: chosen.every(b => !b.pinned && (b.section || '我的 Bots') === s)}));
    items.push({label: many ? '刪除 ' + what + '…' : '刪除 Bot…', run: 'delete', danger: true});
    return items;
  }

  // The delete question for one Bot or several (the Bot form's 刪除 Bot asks it too); deletes one after another when told yes.
  function askDeleteBots(ids) {
    const bots = ids.map(id => state.data.bots.find(b => b.id === id)).filter(Boolean);
    if (!bots.length) return Promise.resolve(false);
    const gone = new Set(bots.map(b => b.id)), live = id => state.data.bots.some(b => b.id === id) && !gone.has(id);
    const inGroups = (state.data.groups || []).filter(g => (g.botIds || []).some(id => gone.has(id)));
    const tooFew = inGroups.map(g => [g.name, g.botIds.filter(live).length]).filter(([, n]) => n <= 1).map(([name, n]) => `${name} 會只剩 ${n} 位`);
    const schedules = (state.data.schedules || []).filter(s => gone.has(s.botId)).length;
    const many = bots.length > 1, it = many ? '它們' : '它';
    return ask({title: many ? `刪除 ${bots.length} 個 Bot？` : `刪除「${bots[0].name}」？`, lines: [
      many ? '要刪除：' + bots.map(b => '「' + b.name + '」').join('、') : '',
      it + '和' + it + '的對話會先收起來，之後可以到「設定 > 資料控管 > 最近刪除的 Bot」按「喚回」找回（回覆過的 Bot 才會列在那裡；至少留 30 天，最近 30 個會一直留著）。',
      inGroups.length ? `${it}在這些群組裡：${inGroups.map(g => g.name).join('、')}，刪除後會少成員，喚回後也不會自動加回。` + (tooFew.length ? `${tooFew.join('、')}，要再加成員才能討論。` : '') : '',
      schedules ? `${it}的 ${schedules} 個排程會一起刪除，喚回後不會回來。` : ''],
      run: async () => {
        let done = 0;
        for (const b of bots) {
          try { await api('bots/' + encodeURIComponent(b.id), {method: 'DELETE'}); done++; }
          catch (err) { if (done) refresh(); throw new Error((done ? `已刪除 ${done} 個，` : '') + `「${b.name}」沒有刪除：` + (err.message || '請再試一次。')); }
        }
      }});
  }

  // After a delete (#422): nobody else's conversation opens in its place, and the toast can bring them back at once.
  async function afterDeleteBots(ids) {
    const was = state.selected, shown = ids.includes(was);
    if (shown) { state.selected = null; state.unpicked = true; }
    toast(ids.length > 1 ? `已刪除 ${ids.length} 個 Bot` : '已刪除 Bot', 8000, {label: '復原', run: async () => {
      let done = 0;
      try {
        for (const id of ids.slice().reverse()) { await post('bots/' + encodeURIComponent(id) + '/restore'); done++; }  // #451④: last deleted first, so each goes back to its own place
        if (shown && !state.selected) state.selected = was;  // #451②: the one that was open, not ids[0]
        await refresh();
        toast(ids.length > 1 ? `已復原 ${ids.length} 個 Bot，對話都還在` : '已復原，對話都還在');
      } catch (err) { await refresh().catch(() => {}); toast((done ? `已復原 ${done} 個，` : '') + (err.message || '請再試一次。')); }
    }});
    await refresh();
  }

  const botRows = () => [...document.querySelectorAll('.sidebar .side-row[data-action="select-bot"]')].map(el => el.dataset.id);
  function dropPicks() {
    closeBotMenu();
    if (!state.multi.ids.length && !state.multi.anchor) return;
    state.multi = {ids: [], anchor: null};
    document.querySelectorAll('.sidebar .side-row.picked').forEach(el => { el.classList.remove('picked'); el.removeAttribute('aria-selected'); });
  }
  const closeBotMenu = () => document.getElementById('bot-menu')?.remove();

  // On the window, ahead of the page's own click handlers: a Shift or Cmd click picks, and does not open the Bot.
  window.addEventListener('click', e => {
    if (e.target.closest?.('#bot-menu')) return;
    closeBotMenu();
    const row = e.target.closest?.('.sidebar .side-row[data-action="select-bot"]');
    const how = e.shiftKey ? 'shift' : (e.metaKey || e.ctrlKey) ? 'cmd' : '';
    if (!row || !how) { if (!e.target.closest?.('#ask-root')) dropPicks(); return; }
    e.preventDefault(); e.stopImmediatePropagation();
    state.multi = multiPick(state.multi, botRows(), row.dataset.id, how);
    render(true);
  }, true);
  // Shift-click would otherwise also select the text between the two rows.
  window.addEventListener('mousedown', e => { if ((e.shiftKey || e.metaKey) && e.target.closest?.('.sidebar .side-row[data-action="select-bot"]')) e.preventDefault(); }, true);
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || e.defaultPrevented || state.modal || document.getElementById('ask-root')) return;
    if (document.getElementById('bot-menu')) { e.preventDefault(); closeBotMenu(); return; }
    if (state.multi.ids.length) { e.preventDefault(); dropPicks(); }
  });
  window.addEventListener('blur', closeBotMenu);
  document.addEventListener('scroll', closeBotMenu, true);

  window.addEventListener('contextmenu', e => {
    const row = e.target.closest?.('.sidebar .side-row[data-action="select-bot"]');
    closeBotMenu();
    if (!row) return;
    e.preventDefault();
    const id = row.dataset.id;
    if (!state.multi.ids.includes(id)) dropPicks();
    const ids = state.multi.ids.includes(id) ? state.multi.ids.slice() : [id];
    const items = multiMenu(ids, state.data.bots, sectionNames());
    const menu = document.createElement('div');
    menu.id = 'bot-menu'; menu.className = 'popup bot-menu'; menu.setAttribute('role', 'menu');
    menu.innerHTML = items.map((x, i) => x.head ? `<div class="bot-menu-head">${esc(x.label)}</div>` : `<button type="button" class="nav-item ${x.section ? 'bot-menu-sub' : ''} ${x.danger ? 'bot-menu-danger' : ''}" role="menuitem" data-menu="${i}" ${x.off ? 'disabled' : ''}>${esc(x.label)}</button>`).join('');
    document.body.appendChild(menu);
    const w = menu.offsetWidth, h = menu.offsetHeight;
    menu.style.left = Math.max(4, Math.min(e.clientX, innerWidth - w - 4)) + 'px';
    menu.style.top = Math.max(4, Math.min(e.clientY, innerHeight - h - 4)) + 'px';
    menu.addEventListener('click', async ev => {
      const x = items[ev.target.closest('[data-menu]')?.dataset.menu];
      if (!x || x.off) return;
      closeBotMenu();
      if (x.run === 'edit') {
        const b = state.data.bots.find(b => b.id === ids[0]);
        if (b) botModal(b);
      } else if (x.run === 'pin' || x.run === 'unpin' || x.run === 'move') {
        const change = x.run === 'move' ? {pinned: false, section: x.section} : {pinned: x.run === 'pin'};
        const bots = changedBots(state.data.bots, ids, change);
        await saveArrangement(bots, [...new Set([...sectionNames(), ...bots.filter(b => !b.pinned).map(b => b.section || '我的 Bots')])]);
        dropPicks();
      } else if (x.run === 'delete') {
        if (await askDeleteBots(ids)) {
          dropPicks();
          await afterDeleteBots(ids);
        }
      }
    });
    menu.querySelector('button:not([disabled])')?.focus({preventScroll: true});
  }, true);
