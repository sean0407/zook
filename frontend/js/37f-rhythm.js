  // 工作節奏: the words in the bubble of a reply that is still running. Only the opening line is fixed text; the rest is what the
  // CLI really reported (progress.py: now = a step begun and not finished, step = the last one finished). A command's content is
  // never shown here, only that one ran (progress.py words it).
  const OPENING_LINE = '收到，我先處理。';
  function runningWords(m, jobs) {
    const list = Object.values(jobs || state.jobDetails || {}), j = m && list.find(x => x && x.messageId === m.id && x.status === 'running');
    const p = j && j.progress, now = p && (typeof p.now === 'string' ? p.now : ''), step = p && (typeof p.step === 'string' ? p.step : '');
    if (now) return '正在' + now.replace(/[…。.]+$/, '') + '…';
    if (step) return '剛剛：' + step.replace(/[…。.]+$/, '') + '，繼續處理…';
    return OPENING_LINE;
  }
