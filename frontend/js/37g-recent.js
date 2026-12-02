  // 工作節奏 (步驟二): the last few real steps a running reply took (progress.recent, progress.py), newest first, for the small list under the wait line (37b-progress.js).
  function recentSteps(j) {
    const list = Array.isArray(j?.progress?.recent) ? j.progress.recent : [];
    return list.map(r => String(r?.text || '').trim()).filter(Boolean).slice(-3).reverse().map(t => t.length > 60 ? t.slice(0, 59) + '…' : t);
  }
  function recentList(j) {
    const steps = recentSteps(j);
    return steps.length ? `<div class="wait-recent">${steps.map(t => `<div>${esc(t)}</div>`).join('')}</div>` : '';
  }
