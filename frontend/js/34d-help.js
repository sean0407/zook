
  // 從這裡開始 and 說明 (#308, #66①, #272): where to begin, said plainly, each step one click away. 說明 is in 我的工作區 (#361: no 常用 in the sidebar).
  const START_STEPS = [
    {title: '加帳號', note: '先登入一家 AI（例如 ChatGPT 或 Claude 帳號）。登入由官方工具完成，Zook 看不到密碼。', go: 'data-action="page" data-id="usage"', label: '前往加帳號'},
    {title: '建第一個 Bot', note: '取個名字、說它要幫你做什麼。也可以直接用左邊現成的 Bot。', go: 'data-action="new-bot"', label: '新增 Bot'},
    {title: '問一句話、看檔案', note: '在下方輸入想做的事。Bot 交出的檔案會列在回覆下面，也可以在右側「產出」打開資料夾。', go: 'data-start="ask"', label: '開始輸入'},
    {title: '建群組', note: '讓幾個 Bot 一起討論或分工，例如一個找資料、一個寫報告。', go: 'data-action="new-group"', label: '新增群組'},
    {title: '看用量', note: '每家 AI 還剩多少額度、每個 Bot 用了多少。', go: 'data-action="page" data-id="usage"', label: '看用量'}];
  // #380: only in 說明 (no longer on the empty chat).
  function startCard() {
    const steps = START_STEPS.map((s, i) => `<li><span class="guide-mark" aria-hidden="true">${i + 1}</span><div class="guide-copy"><strong>${s.title}</strong><span>${s.note}</span></div><button type="button" class="secondary small-btn" ${s.go}>${s.label}</button></li>`).join('');
    return `<section class="start-card" aria-label="從這裡開始"><div class="guide-head"><strong>從這裡開始</strong></div><ol class="guide-steps start-steps">${steps}</ol></section>`;
  }

  // 說明: where to begin, where each thing is, and a few answers.
  const HELP_PAGES = [['usage', '各模型使用量', '加帳號、登入，看每家還剩多少額度'], ['schedules', '排程', '讓 Bot 每天或每週自動做一件事'], ['knowledge', '知識庫', '放資料給 Bot 查，回答時會引用'],
    ['memory', '記憶', 'Bot 自己記住的偏好，可以查看和刪除'], ['skills', 'Skills 與連接器', '給所有 Bot 的做事方法和外部服務'], ['activity', '活動紀錄', '設定變更、核准和對外動作的紀錄'], ['settings', '設定', '外觀、權限、預設 AI、備份等']];
  const HELP_FAQ = [['Bot 沒有回覆？', '到「各模型使用量」看那一家是不是還沒登入或額度用完。'],
    ['檔案在哪裡？', 'Bot 交出的檔案列在回覆下面；右側「顯示詳情」的「產出」可以在 Finder 打開資料夾。'],
    ['密碼安全嗎？', '登入由各家官方工具完成，Zook 看不到密碼；金鑰只存在這台 Mac 的鑰匙圈。']];
  function helpPage() {
    const pages = HELP_PAGES.map(([id, name, what]) => settingRow(name, what, `<button type="button" class="secondary small-btn" data-action="page" data-id="${id}">前往</button>`)).join('');
    const faq = HELP_FAQ.map(([q, a]) => `<div class="help-faq"><strong>${q}</strong><p class="muted">${a}</p></div>`).join('');
    return `${startCard()}<h2 class="settings-h">功能在哪裡</h2><div class="setting-list">${pages}</div><h2 class="settings-h">常見問題</h2>${faq}`;
  }

  document.addEventListener('click', async e => {
    const el = e.target.closest?.('[data-start]');
    if (!el) return;
    if (el.dataset.start === 'ask') {
      if (!activeBot()) { botModal(); return; }
      if (state.page !== 'chat' || state.groupId) { state.page = 'chat'; state.groupId = null; render(); }
      $('#chat-input')?.focus();
      return;
    }
  });
