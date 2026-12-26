  // #238: a failed reply says what kind of failure it was, whether simply trying again helps, what to do next, and offers buttons that
  // only start what already exists (answer again, another model, the usage page, a new chat, the Bot's settings, macOS's privacy page).
  const FAILURE_BUTTONS = {
    retry: () => 'data-action="redo-again"', 'redo-model': () => 'data-action="redo-model"', usage: (a, j) => `data-action="usage-card" data-id="${esc((j.ran || [])[0] ? j.ran[0] + (j.ran[2] ? '::' + j.ran[2] : '') : '')}"`,
    connector: a => `data-action="connector-go" data-name="${esc(a.name || '')}"`, 'connector-off': a => `data-action="connector-off-retry" data-name="${esc(a.name || '')}"`,
    'new-chat': () => 'data-action="new-chat"', 'edit-bot': () => 'data-action="edit-bot"', settings: a => `data-action="open-privacy" data-pane="${esc(a.pane || '')}"`,
  };
  function failureJob(m) { return Object.values(state.jobDetails).find(j => j.messageId === m.id); }
  function failureWhen(iso) {
    const at = new Date(iso); if (isNaN(at)) return '';
    const time = at.toLocaleTimeString('zh-TW', {hour: '2-digit', minute: '2-digit', hour12: false});
    return at.toDateString() === new Date().toDateString() ? time : `${dayWeek(at)}${time}`;  // #77④: 12/1（週二）18:00
  }
  // The card for a failed reply, or '' when the reply has no kind yet (an older Zook, or a reply that did not fail). Buttons only on
  // the last reply of a Bot's conversation while nothing runs: that is the reply 重試 and 換模型 act on. What it had written stays above the card.
  const mayRepeat = job => !!job && (!!job.mayHaveActed || (job.status !== 'completed' && !!job.usedTools));  // what it did cannot be told: answering again may do it twice
  function failureCard(m, withButtons) {
    if (m.status !== 'failed') return '';
    const job = failureJob(m), f = job?.failure;
    if (!f) return '';
    const when = f.resetAt ? failureWhen(f.resetAt) : '';
    const buttons = withButtons ? (f.actions || []).filter(a => FAILURE_BUTTONS[a.action]).map((a, i) => `<button type="button" class="${i ? 'link' : 'primary small-btn'}" ${FAILURE_BUTTONS[a.action](a, job)}>${esc(a.label)}</button>`).join('') : '';
    return `<div class="bubble failure-card"><div class="failure-head"><span class="pill bad">${esc(f.label)}</span><span class="muted">${!f.retry ? '直接重試會一樣失敗' : mayRepeat(job) ? '可以重試，但做過的動作可能再做一次' : '可以直接重試'}</span></div>`
      + `<p class="failure-why">${esc(job.error || '回覆失敗。')}</p><p class="failure-next"><strong>下一步：</strong>${esc(f.next)}${when ? `（額度約 ${esc(when)} 恢復）` : ''}</p>`
      + (buttons ? `<div class="failure-actions">${buttons}</div>` : '') + '</div>';
  }
  // #369: a connector that was refused is fixed on the connectors page, not by signing the model in again. 去連接器 opens that page
  // searched to the connector and marks its card; 關閉這個連接器再重試 switches it off for every Bot and answers again without it.
  async function findConnector(id, name) {
    if (!state.integrations?.mcp) state.integrations = await api('integrations');
    const list = state.integrations.mcp || [], low = String(name || '').toLowerCase();
    if (id) return list.find(i => i.id === id) || null;
    // By name only when exactly one connector has it: two of the same name are never guessed between (nothing is switched off by mistake).
    const exact = list.filter(i => name && i.name === name), loose = list.filter(i => low && String(i.name).toLowerCase() === low);
    return exact.length === 1 ? exact[0] : !exact.length && loose.length === 1 ? loose[0] : null;
  }
  async function openConnector(id, name) {
    const c = await findConnector(id, name);
    state.dirQuery = c?.name || name || ''; state.dirFresh = c?.id || '';
    await loadPage('mcp');
    if (c) document.querySelector(`[data-card="${CSS.escape(c.id)}"]`)?.scrollIntoView({behavior: 'smooth', block: 'center'});
    else if (name && !(state.integrations?.mcp || []).some(i => String(i.name).toLowerCase() === String(name).toLowerCase())) toast(`找不到連接器「${name}」，可能已經移除或改名`);
  }
  async function connectorOffRetry(id, name) {
    const b = activeBot(), c = await findConnector(id, name);
    if (!c) { await openConnector('', name); toast(`認不出是哪一個「${name || ''}」連接器，請在連接器頁自己關閉它`); return; }
    const on = new Set(state.data.settings.sharedMcp || []);
    if (on.delete(c.id)) { state.data.settings = await post('settings', {sharedMcp: [...on]}, 'PATCH'); toast(`已關閉「${c.name}」，所有 Bot 都不會再用它`); }
    if (b && await redoAllowed(b)) await redo(b, {mode: 'again'});
  }
