  // A long conversation (Bot or group): a 「直接到底」 button above the message box (#380: the rail of questions on the right is gone).
  function navTarget() {
    if (state.page !== 'chat') return null;
    const g = state.groupId ? activeGroup() : null, b = g ? null : activeBot();
    return g ? {key: 'group:' + g.id, g} : b ? {key: b.id + ':' + b.chatId, b} : null;
  }
  const toBottomButton = () => '<button type="button" class="to-bottom" data-to-bottom="1" aria-label="直接到最新的訊息" title="直接到最新的訊息" hidden>↓</button>';
  // 直接到底: after a jump far back the page holds a long stretch; going to the newest also goes back to the newest part only.
  function goToBottom() {
    state.focus = null;
    const t = navTarget(), part = t && loadedParts[t.key];
    if (part && part.list.length > 150) { delete loadedParts[t.key]; render(true); }
    const box = $('#conversation'); if (box) box.scrollTo({top: box.scrollHeight, behavior: 'instant'});
    updateChatNav();
  }
  document.addEventListener('click', e => { if (e.target.closest?.('[data-to-bottom]')) goToBottom(); });

  // Whether the newest message is out of sight.
  let navFrame = 0;
  function updateChatNav() {
    navFrame = 0;
    const box = $('#conversation'), down = $('.to-bottom');
    if (box && down) down.hidden = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
  }
  document.addEventListener('scroll', e => { if (e.target?.id === 'conversation' && !navFrame) navFrame = setTimeout(updateChatNav, 60); }, true);  // a timer, not an animation frame: those stop while the window is covered
  window.addEventListener('resize', () => { if (state.page === 'chat') updateChatNav(); });
  let wideBefore = !narrowDetail();
  window.addEventListener('resize', () => {  // the side panel closes when the window gets narrow, and comes back when it is wide again
    const wide = !narrowDetail();
    if (wide === wideBefore) return;
    wideBefore = wide; state.detailOpen = wide; render(true);
  });
  // A narrow window shows the panel over the page: Escape closes it, unless a window, menu or list handled the key first.
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && state.detailOpen && !state.modal && narrowDetail() && !e.defaultPrevented && !e.isComposing && document.querySelector('.detail') && !document.querySelector('.mention-menu:not([hidden])')) {
      state.detailOpen = false; render(true);
    }
  });
