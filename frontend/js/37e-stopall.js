  // 全部停止: one button in the sidebar, shown only while a reply or a group discussion is running anywhere, and Cmd+. does the same.
  // It asks first (the app's own question, ask() in 21-ask.js), then the Mac stops everything at once (POST stop-all, stopall.py).
  // A reply in a group is counted with its group, unless that group already ended or was deleted.
  function stopAllCounts() {
    const groups = (state.data?.groups || []).filter(g => g.status === 'running').map(g => g.id);
    const replies = (state.data?.jobs || []).filter(j => j.status === 'running' && !groups.includes(j.groupId)).length;
    return {replies, groups: groups.length};
  }
  const stopAllText = c => [c.replies ? c.replies + ' 則回覆' : '', c.groups ? c.groups + ' 個群組討論' : ''].filter(Boolean).join('與 ');
  const stopAllBar = () => stopAllText(stopAllCounts()) ? '<div class="stop-all-bar"><button type="button" class="text-btn stop-all-btn" data-stop-all="1" title="停止所有進行中的回覆和群組討論（⌘.）">■ 全部停止</button></div>' : '';
  // A stop that is not on disk yet (stopall.py) says so instead, and stays long enough to be read.
  const stopSaid = (r, text) => { if (!r?.unsaved) return toast(text); if (r.messageId) stoppedAll.add(r.id); toast(r.unsaved, 12000); };
  let stopAllAsking = false;
  // #482: the replies 全部停止 ended; their own 「已停止回覆」 (poll, 30-pages.js) would cover the toast that counts them all.
  const stoppedAll = new Set(), quietStop = jobId => stoppedAll.has(jobId);
  async function stopAllAsk() {
    const counts = stopAllCounts(), what = stopAllText(counts);
    if (!what || stopAllAsking || state.modal || document.querySelector('#ask-root, .modal-overlay')) return;
    stopAllAsking = true;
    try {
      await ask({title: '全部停止？', lines: ['要停止 ' + what + '嗎？', '排隊中的訊息也會清掉。已經完成的內容會保留。'], ok: '全部停止', keep: '取消',
                 run: async () => { const r = await post('stop-all'); (r.items || []).forEach(x => stoppedAll.add(x.id)); stopSaid(r, r.text || '已停止。'); }});
      await refresh();  // CLIs still ending show 正在停止…
    } finally { stopAllAsking = false; }
  }
  document.addEventListener('click', e => { if (e.target.closest?.('[data-stop-all]')) stopAllAsk(); });
  document.addEventListener('keydown', e => {
    if (e.key !== '.' || !e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || e.isComposing || e.defaultPrevented) return;
    if (!stopAllText(stopAllCounts())) return;  // nothing is running: the key does nothing
    e.preventDefault(); stopAllAsk();
  });
