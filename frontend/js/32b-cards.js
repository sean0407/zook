
  // 剩餘額度 on the usage page: one card per account, grouped by CLI (#316, replacing #242's one card per CLI).
  // A card shows what is left; sign-in, version, abilities and removal are behind 詳細. CLIs that are not installed
  // stay out of the grid and are installed from ＋ 新增模型, except while an install is running or has just failed.
  const ACCOUNT_BADGE = {logged_in: ['ok', '已登入'], not_logged_in: ['warn', '尚未登入'], installed: ['', '已安裝'], unknown: ['', '狀態不明'], not_installed: ['warn', '未安裝']};
  // What an install has downloaded so far and how long it has run: the CLIs say nothing meanwhile, and a slow line looked like a hang.
  function downloadWords(l) {
    const g = l?.progress, s = g?.elapsed || 0, mb = (g?.received || 0) / 1e6;
    return g ? [mb >= 0.1 ? `已下載約 ${mb < 10 ? mb.toFixed(1) : Math.round(mb)} MB` : '', `已過 ${s < 60 ? s + ' 秒' : Math.floor(s / 60) + ' 分 ' + s % 60 + ' 秒'}`].filter(Boolean).join('・') : '';
  }
  // Its place on the page. Only these words change every second or so, so they are put in without drawing the page again (an open menu and selected text stay).
  const downloadSpot = (p, lead = '') => `<span data-download="${esc(p.id)}" data-lead="${lead}">${downloadWords(p.install) ? lead + downloadWords(p.install) : ''}</span>`;
  const sameButDownload = (a, b) => { const text = x => JSON.stringify(x, (k, v) => k === 'progress' ? undefined : v); return text(a) === text(b); };
  function showDownloads() {
    document.querySelectorAll('[data-download]').forEach(e => { const words = downloadWords((state.accounts?.providers || []).find(p => p.id === e.dataset.download)?.install); e.textContent = words ? e.dataset.lead + words : ''; });
  }
  // Waits for these CLIs to finish updating, however long a slow line takes; each is stopped by the backend when nothing comes in (dl_wait).
  // The usage page already reads them again meanwhile (pollAccounts) without being redrawn, so this reads only while that one is not running.
  async function updatesEnd(ids) {
    while ((state.accounts?.providers || []).some(p => ids.includes(p.id) && p.install?.state === 'running')) {
      await new Promise(r => setTimeout(r, 1500));
      if (!state.accountPolling) await loadAccounts();
    }
  }
  function flowView(l, kind, id, account = '') {
    if (!l) return '';
    if (l.state === 'running') {
      if (kind === 'install') return `<div class="login-flow"><strong>正在安裝／更新…</strong><p class="muted">${downloadSpot({id, install: l})}</p>${id === 'codex' && l.kind === 'update' ? '<p class="muted">Codex 會更新主程式和背景服務兩份，可能會下載兩次。</p>' : ''}${l.log?.length ? `<pre class="flow-log">${esc(l.log.slice(-6).join('\n'))}</pre>` : ''}<button class="link" data-action="install-cancel" data-id="${esc(id)}">取消</button></div>`;
      return `<div class="login-flow"><strong>${l.deviceCode ? '請在登入頁輸入這組代碼' : '已在瀏覽器開啟登入頁'}</strong>${l.deviceCode ? `<div class="device-code">${esc(l.deviceCode)}</div>` : ''}${l.url ? `<p class="muted">沒有自動開啟？<a href="${esc(l.url)}" rel="noopener noreferrer">點這裡開啟登入頁</a></p>` : '<p class="muted">正在等待 CLI 提供登入網址…</p>'}${l.needsCode ? `<form class="code-form" id="account-code-form" data-id="${esc(id)}" data-account="${esc(account)}"><input name="code" placeholder="如果頁面顯示授權碼，貼在這裡" aria-label="授權碼" autocomplete="off"><button class="primary">送出</button></form>` : ''}<button class="link" data-action="account-cancel" data-id="${esc(id)}" data-account="${esc(account)}">取消登入</button></div>`;
    }
    if (l.state === 'succeeded') return kind === 'install' ? '' : '<div class="login-flow done">登入完成。</div>';  // #424: a finished install is a 4-second toast (installDone)
    return `<div class="login-flow error-text">${esc(l.error || (kind === 'install' ? '安裝沒有完成。' : '登入沒有完成。'))}${kind === 'install' && l.log?.length ? `<pre class="flow-log">${esc(l.log.slice(-6).join('\n'))}</pre>` : ''}</div>`;
  }
  // Percent left in one limit; a limit whose reset time has passed is full again (the same rule as the rings).
  function windowLeft(w) {
    if ('left' in w) return w.left;  // already worked out by Zook (quota_view, #323): the same figure as the rings and the replies
    const r = w.resetsAt, t = r == null ? NaN : new Date(typeof r === 'number' ? (r > 1e12 ? r : r * 1000) : r).getTime();
    if (!isNaN(t) && t <= Date.now()) return 100;
    return Math.round(Math.max(0, Math.min(100, 100 - (Number(w.usedPercent) || 0))) * 10) / 10;
  }
  // When a limit is full again, in words. A CLI that gives no time (Grok) gets 未提供重置時間 instead of a blank.
  const resetWords = r => fmtReset(r) || '未提供重置時間';
  // The day and hour a limit is full again (11/25 週二 18:00), for 下一步; empty when the CLI gives no time.
  function resetClock(r) {
    const t = r == null ? NaN : new Date(typeof r === 'number' ? (r > 1e12 ? r : r * 1000) : r).getTime();
    return isNaN(t) ? '' : new Date(t).toLocaleString('zh-TW', {month: 'numeric', day: 'numeric', weekday: 'short', hour: '2-digit', minute: '2-digit'});
  }
  // The bars of one account. A used-up limit stops the account whatever the other limits of the same model show (an Antigravity
  // account has limits per model, 'Gemini · 每週'), so those are greyed and say which limit stops them instead of a green 100%.
  // Only a used-up weekly limit stops the others (as the sidebar rings show it); a five-hour one that is used up leaves the weekly figure as it is.
  function quotaRows(windows) {
    const group = l => l.includes(' · ') ? l.split(' · ')[0] : '', period = l => l.split(' · ').pop();
    const rows = (windows || []).map(w => ({label: String(w.label || ''), left: windowLeft(w), resetsAt: w.resetsAt}));
    return rows.map(r => {
      const stop = rows.find(x => x !== r && x.left <= 0 && period(x.label).includes('週') && group(x.label) === group(r.label)), blocked = !!stop && r.left > 0;
      const note = blocked ? `被${period(stop.label)}額度擋住，${stop.resetsAt == null ? '這家沒有說何時重置' : resetWords(stop.resetsAt)}` : r.left >= 100 ? '' : resetWords(r.resetsAt);
      return `<div class="quota-row ${blocked ? 'blocked' : ''}"><div class="quota-label"><span>${esc(r.label)}</span><span><b>${blocked ? '暫時不能用' : '剩餘 ' + r.left + '%'}</b></span></div><div class="quota-track left-track"><div class="quota-bar ${blocked ? 'off' : r.left < 20 ? 'warn' : ''}" style="width:${r.left}%"></div></div><small class="quota-reset">${esc(note)}</small></div>`;
    }).join('');
  }
  const cliShort = p => String(p.name).split('（')[0];
  // What a CLI reports when a limit is reached, in plain words; an unknown one still says the account cannot be used now.
  const LIMIT_WORDS = {workspace_owner_credits_depleted: '工作區的點數用完了，這個帳號暫時不能用（要由工作區擁有者加值）', usage_limit_reached: '額度用完了，等重置後才能再用', rate_limit_reached: '額度用完了，等重置後才能再用'};
  const limitNow = s => !!s?.limitReached && Date.now() - Date.parse(s.updatedAt) < 30 * 60e3;  // same half hour as the backend's limit_reached_now
  const limitWords = code => LIMIT_WORDS[code] || (/credit/i.test(code) ? '點數用完了，這個帳號暫時不能用' : '已達使用上限，這個帳號暫時不能用');
  // How much one account has left, for the cards and the Bot form: 'out' (cannot be used now) wins over what the bars still show,
  // 'low' is under 20%. reset is when it can be used again, in words; it is empty when the CLI does not say.
  const resetTime = r => r == null ? NaN : new Date(typeof r === 'number' ? (r > 1e12 ? r : r * 1000) : r).getTime();
  function accountLevel(provider, account) {
    const q = quotaFor(provider, account || undefined), s = q?.quota, v = q?.view;
    if (!s || q.apiBilling || q.noQuotaApi) return {level: ''};
    if (v) return viewLevel(v);
    const wins = (s.windows || []).map(w => ({left: windowLeft(w), resetsAt: w.resetsAt, group: String(w.label || '').includes(' · ') ? String(w.label).split(' · ')[0] : ''})), empty = wins.filter(w => w.left <= 0);
    if (limitNow(s) || empty.length) {
      const last = empty.some(w => isNaN(resetTime(w.resetsAt))) ? null : empty.sort((a, b) => resetTime(b.resetsAt) - resetTime(a.resetsAt))[0];  // one without a time: nobody knows when
      return {level: 'out', reset: last ? fmtReset(last.resetsAt) : '', clock: last ? resetClock(last.resetsAt) : '', why: limitNow(s) ? limitWords(s.limitReached) : '', ...groupsOf(wins, empty[0]?.group)};
    }
    const low = wins.filter(w => w.left < 20).sort((a, b) => a.left - b.left)[0];
    return low ? {level: 'low', left: Math.round(low.left), reset: fmtReset(low.resetsAt), ...groupsOf(wins, low.group)} : {level: ''};
  }
  // The same, from Zook's own reading of the account (quota_view): what every screen and every reply goes by (#323).
  function viewLevel(v) {
    const wins = (v.windows || []).filter(w => w.left != null).map(w => ({left: w.left, resetsAt: w.resetsAt, group: String(w.label || '').includes(' · ') ? String(w.label).split(' · ')[0] : ''}));
    if (v.level === 'unknown') return {level: 'unknown', note: v.note || '額度無法確定'};
    if (v.level === 'out') return {level: 'out', reset: v.outReset != null ? fmtReset(v.outReset) : '', clock: v.outReset != null ? resetClock(v.outReset) : '', /* outReset: a limit that is used up explains it, and it comes back without paying */ why: v.limitNow ? v.outReset != null ? LIMIT_WORDS.usage_limit_reached : limitWords(v.limitCode) : '', ...groupsOf(wins, v.outGroup)};
    if (v.level !== 'low') return {level: ''};
    const low = wins.filter(w => w.left < 20).sort((a, b) => a.left - b.left)[0];
    return {level: 'low', left: Math.round(low ? low.left : v.left), reset: low ? fmtReset(low.resetsAt) : '', ...groupsOf(wins, low?.group)};
  }
  // An account with limits per kind of model (Antigravity: 「Claude 與 GPT 模型」, 「Gemini 模型」): which kind the figure is about,
  // and what each other kind still has, so 6% is not read as the whole account (#43④).
  function groupsOf(wins, group) {
    if (!group) return {};
    const rest = [...new Set(wins.map(w => w.group).filter(g => g && g !== group))].map(g => g + '還剩 ' + Math.round(Math.min(...wins.filter(w => w.group === g).map(w => w.left))) + '%');
    return {group, rest: rest.join('、')};
  }
  const levelMark = l => l.level === 'out' ? '・已用完' : l.level === 'low' ? '・剩不到 20%' : l.level === 'unknown' ? '・額度無法確定' : '';
  // The line under 模型與帳號 in the Bot form when the chosen account is used up or nearly so. It only tells; nothing is blocked.
  function quotaWarnText(choice) {
    const [p, a] = String(choice || '').split('::');
    if (p === 'auto') return '';
    const l = accountLevel(p || state.data.settings.provider || 'codex', a || '');
    const which = l.group ? `的「${l.group}」` : '', rest = l.rest ? `（${l.rest}）` : '';
    if (l.level === 'out') return `這個帳號${which}額度已用完${rest}，${l.group ? '用這類模型' : '現在'}傳訊息會失敗` + (l.reset ? '，' + l.reset : '；等額度重置或換一個帳號') + '。';
    if (l.level === 'unknown') return `這個帳號${l.note}。傳訊息會照常用它，真的用完時照「備用模型」的設定換。`;
    if (l.level === 'low') return `這個帳號${which}只剩 ${l.left}% 額度${rest}，可能很快用完` + (l.reset ? '，' + l.reset : '') + '。';
    return '';
  }
  function loginButtons(p, a) {
    const acct = a ? a.id : '', signed = (a || p).status === 'logged_in';
    if (a && a.type !== 'login') return '';
    if (p.terminalLogin && (!a || p.id === 'antigravity')) return `<button class="${signed ? 'secondary' : 'primary'}" data-action="terminal-login" data-id="${esc(p.id)}" data-account="${esc(acct)}">${signed ? '重新登入' : ['gemini', 'antigravity'].includes(p.id) ? '用 Google 帳號登入' : '在終端機登入'}</button>`;
    return (p.loginMethods || []).map((m, i) => `<button class="${i === 0 && !signed ? 'primary' : 'secondary'}" data-action="account-login" data-id="${esc(p.id)}" data-account="${esc(acct)}" data-method="${esc(m.id)}" ${m.id === 'device' ? 'title="用另一台裝置（例如手機）打開登入網頁，輸入這裡顯示的代碼完成登入"' : ''}>${signed && i === 0 ? '重新登入' : esc(m.label)}</button>`).join('');
  }
  // 下一步 on a used-up card, in plain words: another signed-in account that still has room (same CLI first), and/or when this one resets.
  function outNext(p, a, lv) {
    const spare = [p, ...(state.accounts?.providers || []).filter(x => x.id !== p.id)].filter(x => x.installed).flatMap(x => [{x, b: null}, ...(x.profiles || []).map(b => ({x, b}))])
      .find(({x, b}) => (x.id !== p.id || (b ? b.id : '') !== (a ? a.id : '')) && (b || x).status === 'logged_in' && !(b ? b.type === 'key' : quotaFor(x.id)?.apiBilling) && !x.issue && (quotaFor(x.id, b ? b.id : undefined)?.quota?.windows || []).length && !['out', 'unknown'].includes(accountLevel(x.id, b ? b.id : '').level));  // only one known to have room
    const other = spare ? `在 Bot 設定改用「${cliShort(spare.x)}${spare.b ? '（' + spare.b.name + '）' : ''}」` : '';
    if (lv.clock) return `下一步：${other ? other + '，或' : ''}等到 ${lv.clock} 重置後再用。`;
    return `下一步：${other ? other + '；' : ''}這家沒有說何時重置，稍後按「偵測使用量」再看${other ? '' : '，或按「＋ 帳號」加入其他帳號'}。`;
  }
  // ---- #316: one card per account, and every card has the same blocks in the same order: head, status, bars, reset times,
  // 下一步 (only when needed), 綁定 Bot, then 詳細 (no 自動選用 switch: Zook never picks an account, #359). The cards of one CLI come together under its title row.
  // The bars every account of one CLI shows, in one order: by kind of model (Antigravity), five hours before weekly.
  const slotGroup = l => l.includes(' · ') ? l.split(' · ')[0] : '', slotRank = l => l.includes('小時') ? 0 : l.includes('週') ? 1 : 2;
  function familySlots(rows) {
    const labels = [];
    for (const {p, a} of rows) {
      const q = quotaFor(p.id, a ? a.id : undefined);
      if (q?.apiBilling || (a && a.type === 'key')) continue;  // paid by use: its old figures are not shown
      for (const w of q?.quota?.windows || []) { const l = String(w.label || ''); if (l && !labels.includes(l)) labels.push(l); }
    }
    const groups = [...new Set(labels.map(slotGroup))];
    return labels.map((l, i) => ({l, i})).sort((x, y) => groups.indexOf(slotGroup(x.l)) - groups.indexOf(slotGroup(y.l)) || slotRank(x.l) - slotRank(y.l) || x.i - y.i).map(x => x.l);
  }
  // The bars of one account on its card, one per slot of its CLI; a slot it has no figure for says 不提供. A used-up weekly limit
  // stops the others of the same kind of model, as in quotaRows. #424: when it resets and the account's other lines (tip) show
  // only while the pointer is on the bar or the bar has the keyboard focus.
  const barRows = windows => (windows || []).map(w => ({label: String(w.label || ''), left: windowLeft(w), resetsAt: w.resetsAt})).filter(r => r.left != null);
  function barRow(r, rows, shown, tip) {
    const period = l => l.split(' · ').pop(), stop = rows.find(x => x !== r && x.left <= 0 && period(x.label).includes('週') && slotGroup(x.label) === slotGroup(r.label)), blocked = !!stop && r.left > 0;
    const when = blocked ? `被${period(stop.label)}額度擋住，${stop.resetsAt == null ? '這家沒有說何時重置' : resetWords(stop.resetsAt)}` : r.left >= 100 ? '額度是滿的' : resetWords(r.resetsAt);
    return `<div class="quota-row ${blocked ? 'blocked' : ''}" tabindex="0" title=""><div class="quota-label"><span>${esc(shown)}</span><span><b>${blocked ? `被${esc(period(stop.label))}額度擋住` : '剩餘 ' + r.left + '%'}</b></span></div><div class="quota-track left-track"><div class="quota-bar ${blocked ? 'off' : r.left < 20 ? 'warn' : ''}" style="width:${r.left}%"></div></div><div class="bar-tip" role="tooltip"><b>${esc(when)}</b>${tip}</div></div>`;
  }
  function slotRows(slots, windows, tip = '') {
    const rows = barRows(windows);
    return slots.map(label => {
      const r = rows.find(x => x.label === label);
      if (!r) return `<div class="quota-row none"><div class="quota-label"><span>${esc(label)}</span><span><b>不提供</b></span></div><div class="quota-track left-track"></div></div>`;
      return barRow(r, rows, label, tip);
    }).join('');
  }
  // #424: what the card no longer shows, in the bar's tip: Zook 內, 額度重置券, a note on the status, 下一步 and 綁定 Bot.
  function tipLines(p, a, q, lv, st) {
    const s = q?.quota || {}, bots = boundBots(p, a), next = st.cls === 'out' ? outNext(p, a, lv) : '';
    return [st.note ? `<p>${esc(st.text + '：' + st.note)}</p>` : '', zookLine(q),
      s.resetCredits ? `<p>額度重置券 ${esc(s.resetCredits)} 張（在 Codex 中使用）</p>` : '',
      s.credits && (s.credits.unlimited || (s.credits.balance && s.credits.balance !== '0')) ? `<p>額外額度：${s.credits.unlimited ? '不限' : esc(s.credits.balance)}</p>` : '',
      next ? `<p>${esc(next)}</p>` : '', `<p>綁定 Bot：${bots.length} 個${bots.length ? '（' + esc(bots.map(b => b.name).join('、')) + '）' : ''}</p>`].join('');
  }
  const issueShort = t => String(t || '').split(/[：，。]/)[0];
  // ② The one status badge: 可用, 快用完 (under 20%), 已用完 or 無法使用, with a short note after it.
  function cardStatus(p, a, lv) {
    const who = a || p, flow = a ? a.login : p.login;
    if (!a && p.install?.state === 'running') return {cls: 'off', text: '無法使用', note: '正在安裝／更新'};
    if (!p.installed) return {cls: 'off', text: '無法使用', note: '尚未安裝'};
    if (['not_logged_in', 'not_installed'].includes(who.status)) return {cls: 'off', text: '無法使用', note: flow?.state === 'running' ? '正在登入' : '尚未登入'};
    if (!a && who.status !== 'logged_in' && (state.data?.rings || []).find(x => x.id === p.id)?.signedIn === false) return {cls: 'off', text: '無法使用', note: '尚未登入'};  // the last sign-in check (#111 #158), until this page reads it again
    if (!a && p.issue) return {cls: 'off', text: '無法使用', note: issueShort(p.issue)};
    const changed = !a && (p.changed || []).length ? '部分功能暫時關閉' : '';
    if (lv.level === 'out') return {cls: 'out', text: '已用完', note: lv.why || (lv.group ? `「${lv.group}」用完了` : '')};
    if (lv.level === 'unknown') return {cls: 'unknown', text: '無法確定', note: '額度讀不準'};
    if (lv.level === 'low') return {cls: 'low', text: '快用完', note: `剩 ${lv.left}%` + (lv.group ? `（${lv.group}）` : '')};
    return {cls: 'ok', text: '可用', note: changed};
  }
  // ③ and ④: the bars (the reset times are in their tips), or one line saying why there are none (paid by use, no figures from this CLI, not signed
  // in, an install or sign-in in progress).
  function cardQuota(p, a, q, slots, tip = '') {
    const who = a || p, flow = a ? a.login : p.login, line = t => `<p class="quota-empty">${esc(t)}</p>`;
    if (!a && p.install?.state === 'running') return {body: flowView(p.install, 'install', p.id), why: '正在安裝／更新', more: downloadSpot(p, '・')};
    if (flow?.state === 'running') return {body: flowView(flow, 'login', p.id, a ? a.id : ''), why: '正在登入'};
    const done = (!a && p.install && p.install.state !== 'running' ? flowView(p.install, 'install', p.id) : '') + (flow && flow.state !== 'running' ? flowView(flow, 'login', p.id, a ? a.id : '') : '');
    if (!p.installed) return {body: done || line('尚未安裝。'), why: '尚未安裝'};
    if (['not_logged_in', 'not_installed'].includes(who.status)) {
      const buttons = loginButtons(p, a);
      return {body: done + (buttons ? `<div class="card-actions">${buttons}</div>` : line(p.loginNote || '登入後才能查看額度。')), why: '尚未登入'};
    }
    if (q?.apiBilling || who.type === 'key') return {body: done + '<div class="quota-billed"><b>API計費</b><small>API 金鑰沒有 5 小時、每週額度，用多少付多少。</small></div>', why: 'API計費'};  // #199 #437
    if (!state.quota) return {body: loadingBlock('正在偵測使用量…'), why: '正在偵測…'};
    if (state.quota.error) return {body: `<p class="error-text small">${offlineText(state.quota.error)}</p>`, why: '讀不到額度'};
    if (!a && p.issue) return {body: done + line('這個登入目前不能用，沒有額度資料。'), why: '這個登入目前不能用'};
    if (q?.noQuotaApi) return {body: line('這個 CLI 不提供額度資料。'), why: '不提供額度資料'};
    const s = q?.quota, wins = q?.view ? q.view.windows || [] : s?.windows || [];
    if (q?.view?.level === 'unknown') return {body: done + `<p class="quota-empty">${esc(q.view.note)}。按右上角「偵測使用量」再讀一次。</p>`, why: '額度無法確定'};
    if (!wins.length) return {body: done + (limitNow(s) ? `<p class="error-text small">${esc(limitWords(s.limitReached))}</p>` : line(q?.quotaUnread ? '讀不到額度。' : '還沒有額度資料，按右上角「偵測使用量」讀取。')), why: limitNow(s) ? '已用完' : '讀不到額度'};
    return {body: done + slotRows(slots, wins, tip), wins};
  }
  // The Bots that answer with this account: their own model and account, or the default model when they have none.
  // #386: the account the user set as this CLI's 預設 (null: the CLI's own sign-in, also when that account was removed).
  const defaultOf = p => (p.profiles || []).find(x => x.id === state.data?.settings?.defaultAccounts?.[p.id]) || null;
  function boundBots(p, a) {
    const dflt = state.data?.settings?.provider || 'codex', acct = a ? a.id : '', own = b => (p.profiles || []).some(x => x.id === b.account) ? b.account : defaultOf(p)?.id || '';
    return (state.data?.bots || []).filter(b => (b.provider || dflt) === p.id && own(b) === acct);
  }
  // #321③: what Zook itself sent through this account (in the bars' tips since #424).
  function zookLine(q) {
    const z = q?.zookUsage, tok = n => n >= 1e4 ? (n / 1e4).toFixed(1).replace(/\.0$/, '') + ' 萬' : String(n || 0), part = (name, x) => x && x.replies ? `${name} ${x.replies} 則・${tok(x.tokens)} Token` : '';
    if (!z) return '';
    const text = [part('5 小時', z.fiveHour), part('7 天', z.week)].filter(Boolean).join('；');
    return `<p class="uc-zook" title="這個帳號在 Zook 裡回覆用掉的量；在 Zook 外用的不算">Zook 內：${esc(text || '近 7 天沒有用到')}</p>`;
  }
  // #424: the status is a dot and a word (可用 green, 已用完 red, others grey); its short note is in the title and the tips.
  const statusDot = st => `<span class="status-badge ${st.cls}" ${st.note ? `title="${esc(st.note)}"` : ''}>${st.text}</span>`;
  const accountName = (p, a) => a ? a.name : p.email || (!defaultOf(p) ? '預設帳號' : '原本的登入');
  const isDefaultAccount = (p, a) => (a ? a.id : '') === (defaultOf(p)?.id || '');
  const detailButton = (p, a) => `<button class="secondary small-btn" data-action="account-detail" data-id="${esc(p.id)}" data-account="${esc(a ? a.id : '')}">詳細</button>`;
  // #424: a card keeps the account, its status, 預設 and the bars; everything else is in the bars' tips or behind 詳細.
  function usageCard(r, slots, many, st) {
    const {p, a} = r, q = quotaFor(p.id, a ? a.id : undefined), key = r.key, isDefault = isDefaultAccount(p, a), name = accountName(p, a);
    const head = `<header class="uc-head"><div class="uc-name-row"><strong class="uc-name" title="${esc(name)}">${esc(name)}</strong>${isDefault ? '<span class="uc-default">✓ 預設</span>' : ''}${statusDot(st)}</div></header>`;
    const quota = cardQuota(p, a, q, slots, tipLines(p, a, q, r.lv, st));
    return `<article class="left-card account-card usage-card uc-${st.cls}${key === state.usageFresh ? ' fresh' : ''}" ${many ? 'draggable="true" title="拖動可以調整同一家帳號的順序" ' : ''}data-row-key="${esc(key)}"><div class="uc-main">${head}<div class="uc-quota">${quota.body}</div></div><footer class="account-foot"><div class="card-actions">${isDefault ? '' : `<button class="secondary small-btn" data-action="set-default-account" data-id="${esc(p.id)}" data-account="${esc(a ? a.id : '')}">設為預設</button>`}${detailButton(p, a)}</div></footer></article>`;
  }
  // #424: the version beside a CLI's name, and 更新 (the same install as 詳細 and 全部更新) when the vendor has a newer one.
  const updateButton = p => p.canInstall && p.install?.state !== 'running' ? `<button class="secondary small-btn cli-update" data-action="provider-install" data-id="${esc(p.id)}" data-command="${esc(p.canUpdate ? '' : p.installCommand || '')}">更新</button>` : '';
  // An update that finished keeps saying so (the toast is gone after 4 seconds), until a newer version is out or Zook restarts.
  const justUpdated = p => p.install?.state === 'succeeded' && p.install.kind === 'update' && !!p.install.was && !!p.version?.current && p.version.current !== p.install.was && !p.version.updateAvailable;
  function versionInfo(p) {
    const v = p.version;
    if (!v?.current) return '';
    if (v.updateAvailable) return `<span class="cli-version">${esc(v.current)} → ${esc(v.latest)} 可更新</span>${updateButton(p)}`;
    if (justUpdated(p)) return `<span class="cli-version cli-updated">✓ 已更新到 ${esc(v.current)}</span>`;
    return `<span class="cli-version">${esc(v.current)}${v.latest ? '（已是最新）' : ''}</span>`;  // #428: the version is always shown
  }
  // What a finished install or update says, for 4 seconds (#424): 已安裝 Codex / Codex 已更新到 0.143.1.
  const installWords = p => p.install?.kind === 'update' && p.install.was && p.install.was === p.version?.current ? `${cliShort(p)} 沒有更新，目前是 ${p.version.current}` : p.install?.kind === 'update' ? `${cliShort(p)} 已更新到 ${p.version?.current || '最新版'}` : `已安裝 ${cliShort(p)}`;
  function installDone(before, after) {
    const was = new Set((before?.providers || []).filter(p => p.install?.state === 'running').map(p => p.id));
    return (after?.providers || []).filter(p => was.has(p.id) && p.install?.state === 'succeeded').map(installWords).join('；');
  }
  // One CLI: a title row with its version, 更新 and ＋ 帳號 across the whole grid, then a card per account. The wrapper takes no room in the grid.
  function familyGroup(f, statuses) {
    const p = f.p, many = f.rows.length > 1, slots = familySlots(f.rows);
    const add = p.installed && (p.canAddLogin || p.canAddKey) ? `<button class="secondary small-btn" data-action="profile-add" data-id="${esc(p.id)}">＋ 帳號</button>` : '';
    const name = cliShort(p), handle = `<span class="drag-handle" role="button" tabindex="0" data-family-handle="${esc(f.key)}" aria-label="調整 ${esc(name)} 的順序：拖動，或按上下鍵移動" title="拖動或按上下鍵調整順序"><svg viewBox="0 0 10 16" width="10" height="16" aria-hidden="true"><circle cx="2.5" cy="3" r="1.4"/><circle cx="7.5" cy="3" r="1.4"/><circle cx="2.5" cy="8" r="1.4"/><circle cx="7.5" cy="8" r="1.4"/><circle cx="2.5" cy="13" r="1.4"/><circle cx="7.5" cy="13" r="1.4"/></svg></span>`;
    return `<div class="usage-family" data-card-key="${esc(f.key)}"><div class="usage-family-head" draggable="true" title="拖動可以調整各家的順序">${handle}<h3>${esc(cliShort(p))}${p.custom ? ' <span class="pill">自訂</span>' : ''}</h3>${versionInfo(p)}<span class="family-tools">${add}</span></div>${f.rows.map(r => usageCard(r, slots, many, statuses.get(r.key))).join('')}</div>`;
  }
  // #424 列表: every account on one row, in the same order as the cards. A limit an account does not have says so.
  const USAGE_VIEWS = [{id: 'cards', name: '顯示方式：卡片'}, {id: 'list', name: '顯示方式：列表'}];
  const usageView = () => { try { return localStorage.getItem('zook-usage-view') === 'list' ? 'list' : 'cards'; } catch (_) { return 'cards'; } };
  function listCell(rows, pick, none, tip) {
    const mine = rows.filter(r => pick(r.label)), r = mine.sort((x, y) => x.left - y.left)[0];
    if (!r) return `<div class="ul-cell" role="cell"><span class="ul-na">${esc(none)}</span></div>`;
    return `<div class="ul-cell" role="cell">${barRow(r, rows, slotGroup(r.label), tip)}</div>`;
  }
  function listRow(r, first, st) {
    const {p, a} = r, q = quotaFor(p.id, a ? a.id : undefined), quota = cardQuota(p, a, q, []), tip = tipLines(p, a, q, r.lv, st), rows = barRows(quota.wins);
    const five = l => l.split(' · ').pop().includes('小時');
    const cells = quota.wins ? listCell(rows, five, '沒有 5 小時額度', tip) + listCell(rows, l => !five(l), '沒有每週額度', tip) : `<div class="ul-cell ul-why" role="cell"><span class="ul-na">${esc(quota.why)}${quota.more || ''}</span></div>`;
    return `<div class="ul-row" role="row" data-row-key="${esc(r.key)}"><span class="ul-prov" role="cell">${esc(cliShort(p))}${first && p.version?.updateAvailable ? updateButton(p) : first && justUpdated(p) ? '<span class="cli-version cli-updated">✓ 已更新</span>' : ''}</span><span class="ul-acct" role="cell" title="${esc(accountName(p, a))}">${esc(accountName(p, a))}</span><span role="cell">${statusDot(st)}</span><span class="uc-default" role="cell">${isDefaultAccount(p, a) ? '✓ 預設' : ''}</span><span class="ul-bots" role="cell">${boundBots(p, a).length}</span>${cells}<span role="cell">${detailButton(p, a)}</span></div>`;
  }
  function usageList(fams, statuses) {
    const head = ['模型', '帳號', '狀態', '預設', 'Bot', '5 小時', '每週', '詳細'].map(t => `<span role="columnheader">${t}</span>`).join('');
    return `<div class="usage-list" role="table" aria-label="各帳號的剩餘額度"><div class="ul-row ul-head" role="row">${head}</div>${fams.flatMap(f => f.rows.map((r, i) => listRow(r, i === 0, statuses.get(r.key)))).join('')}</div>`;
  }
  // The order: dragged by the user (自訂), or most left first (自動); kept in the settings so the phone lists them the same way.
  // The setting stays a list of account keys ('codex', 'codex::<id>'), as before the families: a family comes where its first
  // account comes, and its accounts keep their order inside it.
  const cardKey = (p, a) => a ? p.id + '::' + a.id : p.id;
  function orderedCards(shown) {
    const cards = shown.flatMap(p => [{p, a: null}, ...(p.profiles || []).map(a => ({p, a}))]).map((c, i) => ({...c, key: cardKey(c.p, c.a), i}));
    const saved = Array.isArray(state.data?.settings?.usageCardOrder) ? state.data.settings.usageCardOrder : [];
    const place = k => { const n = saved.indexOf(k); return n < 0 ? saved.length : n; };
    return cards.sort((x, y) => place(x.key) - place(y.key) || x.i - y.i);  // new accounts after the saved ones; removed ones are simply gone
  }
  // The accounts in order, grouped by CLI: in 自動 the family whose best account has most left comes first.
  function usageFamilies(shown) {
    const fams = [];
    for (const c of orderedCards(shown)) {
      let f = fams.find(x => x.key === c.p.id);
      if (!f) fams.push(f = {key: c.p.id, p: c.p, rows: []});
      f.rows.push(c);
    }
    return fams;
  }
  // The saved order after a card (kind 'card') or an account inside its card (kind 'row') is put before or after another;
  // null when the move is not allowed (an account into another card).
  function usageOrderAfterMove(fams, kind, moving, target, after) {
    fams = fams.map(f => ({key: f.key, rows: [...f.rows]}));
    if (kind === 'card') {
      const m = fams.find(f => f.key === moving), rest = fams.filter(f => f !== m), at = rest.findIndex(f => f.key === target);
      if (!m || at < 0) return null;
      rest.splice(after ? at + 1 : at, 0, m); fams = rest;
    } else {
      const f = fams.find(x => x.rows.includes(moving));
      if (!f || !f.rows.includes(target) || moving === target) return null;
      f.rows = f.rows.filter(k => k !== moving); const at = f.rows.indexOf(target);
      f.rows.splice(after ? at + 1 : at, 0, moving);
    }
    return fams.flatMap(f => f.rows);
  }
  // #317: the arrow keys on a CLI's handle move it one place up (-1) or down (1); null when it is already first or last.
  function usageOrderStep(fams, key, dir) {
    const at = fams.findIndex(f => f.key === key), to = at + dir;
    if (at < 0 || to < 0 || to >= fams.length) return null;
    return usageOrderAfterMove(fams, 'card', key, fams[to].key, dir > 0);
  }
  async function saveCardOrder(change) {
    const before = {...state.data.settings};
    Object.assign(state.data.settings, change); render(true);
    try { state.data.settings = await post('settings', change, 'PATCH'); }
    catch (err) { state.data.settings = before; render(true); await showAfterFailed(err); }
  }
  // #321① #207: when the figures were last read (偵測使用量, the phone or 自動偵測) and what could not be read then.
  const clockOf = t => new Date(t * 1000).toLocaleTimeString('zh-TW', {hour: '2-digit', minute: '2-digit', hour12: false});
  function detectStamp() {
    const r = state.quota?.lastDetect, auto = state.usageAuto?.doneAt || 0;
    if (!r && !auto) return '';
    if (!r || auto > r.at + 60) return `<p class="usage-stamp muted small">已更新於 ${clockOf(auto)}</p>`;
    const failed = (r.failed || []).map(f => `${f.name}：${f.why}`);
    return `<p class="usage-stamp muted small">已更新於 ${clockOf(r.at)}・${r.updated} 個帳號已更新${failed.length ? `</p><p class="usage-stamp error-text small">沒有讀到：${esc(failed.join('；'))}` : ''}</p>`;
  }
  function detectToast(r) {
    if (!r) return '已更新使用量';
    return `已更新 ${r.updated} 個帳號的使用量` + ((r.failed || []).length ? `；${r.failed.map(f => f.name).join('、')} 沒有讀到` : '');
  }
  function accountCards() {
    const list = state.accounts?.providers;
    if (!list) return `<section class="usage-block"><h2>剩餘額度</h2>${loadingBlock('正在向各家 CLI 確認登入狀態，可能要等半分鐘…')}</section>`;
    const shown = list.filter(p => p.installed || p.install?.state === 'running');  // a failed install is retried from ＋ 新增模型
    const waiting = list.length - shown.length;
    const fams = usageFamilies(shown), statuses = new Map();
    for (const f of fams) for (const r of f.rows) { r.lv = r.p.installed ? accountLevel(r.p.id, r.a ? r.a.id : '') : {level: ''}; statuses.set(r.key, cardStatus(r.p, r.a, r.lv)); }
    return `<section class="usage-block"><div class="overview-head"><h2>剩餘額度</h2></div>${detectStamp()}${shown.length ? usageView() === 'list' ? usageList(fams, statuses) : `<div class="usage-grid">${fams.map(f => familyGroup(f, statuses)).join('')}</div>` : '<div class="blank">還沒有安裝任何模型，按右上角「＋ 新增模型」。</div>'}${waiting ? `<p class="muted small">另有 ${waiting} 個已加入但尚未安裝的模型，可在「＋ 新增模型」安裝。</p>` : ''}</section>`;
  }
  // Dragging: a card goes before or after another card of the same CLI; a CLI's title row (its handle) moves all its cards before or
  // after another CLI, and the line above or below the whole CLI shows where it lands (#317). (#364: the only order; no 自動 sort.)
  let draggingUsage = null;
  const clearCardMarks = () => document.querySelectorAll('.usage-family:is(.drop-before, .drop-after), .usage-card:is(.drop-before, .drop-after)').forEach(el => el.classList.remove('drop-before', 'drop-after'));
  const cardDrop = e => {
    const fam = draggingUsage && e.target.closest?.('[data-card-key]');
    if (!fam) return null;
    if (draggingUsage.kind === 'row') {
      const el = e.target.closest('[data-row-key]');
      if (!el || el.dataset.rowKey === draggingUsage.key || fam.dataset.cardKey !== draggingUsage.family) return null;
      const r = el.getBoundingClientRect();
      return {el, key: el.dataset.rowKey, after: e.clientX > r.left + r.width / 2};
    }
    if (fam.dataset.cardKey === draggingUsage.key) return null;
    const r = fam.getBoundingClientRect();
    return {el: fam, key: fam.dataset.cardKey, after: e.clientY > r.top + r.height / 2};
  };
  document.addEventListener('dragstart', e => {
    const el = e.target.closest?.('[draggable="true"]'), fam = el?.closest('[data-card-key]');
    if (!fam || e.target.closest('button, input, a, .dd, label, summary')) return;
    const row = el.dataset.rowKey !== undefined;
    draggingUsage = {kind: row ? 'row' : 'card', key: row ? el.dataset.rowKey : fam.dataset.cardKey, family: fam.dataset.cardKey};
    e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', draggingUsage.key);
    const faded = row ? el : fam;
    requestAnimationFrame(() => faded.classList.add('dragging'));
  });
  document.addEventListener('dragend', () => { draggingUsage = null; clearCardMarks(); document.querySelectorAll('.usage-card.dragging, .usage-family.dragging').forEach(el => el.classList.remove('dragging')); });
  document.addEventListener('dragover', e => {
    const t = cardDrop(e);
    if (!t) return;
    e.preventDefault(); e.dataTransfer.dropEffect = 'move';
    const cls = t.after ? 'drop-after' : 'drop-before';
    if (!t.el.classList.contains(cls)) { clearCardMarks(); t.el.classList.add(cls); }
  });
  document.addEventListener('drop', e => {
    const t = cardDrop(e), moving = draggingUsage;
    clearCardMarks();
    if (!t) return;
    e.preventDefault(); draggingUsage = null;
    (moving.kind === 'row' ? window.moveUsageRow : window.moveUsageCard)(moving.key, t.key, t.after);
  });
  // Also what the drop above does; usable without a mouse (and by the browser tests).
  const shownFamilies = () => [...document.querySelectorAll('[data-card-key]')].map(el => ({key: el.dataset.cardKey, rows: [...el.querySelectorAll('[data-row-key]')].map(r => r.dataset.rowKey)}));
  const saveMoved = keys => {
    if (!keys) return false;
    saveCardOrder({usageCardOrder: keys});
    return true;
  };
  const moveUsage = kind => (moving, target, after) => saveMoved(moving ? usageOrderAfterMove(shownFamilies(), kind, moving, target, after) : null);
  window.moveUsageCard = moveUsage('card');
  window.moveUsageRow = moveUsage('row');
  // The keyboard: up and down on a CLI's handle move the whole CLI; the handle keeps the focus and says where it went.
  document.addEventListener('keydown', e => {
    const key = e.target.dataset?.familyHandle;
    if (key === undefined || !['ArrowUp', 'ArrowDown'].includes(e.key) || e.altKey || e.metaKey || e.ctrlKey) return;
    e.preventDefault();
    const fams = shownFamilies(), dir = e.key === 'ArrowUp' ? -1 : 1;
    if (!saveMoved(usageOrderStep(fams, key, dir))) return;
    const handle = [...document.querySelectorAll('[data-family-handle]')].find(x => x.dataset.familyHandle === key), place = fams.findIndex(f => f.key === key) + dir + 1;
    handle?.focus(); handle?.scrollIntoView?.({block: 'nearest'});
    toast(`${handle?.closest('.usage-family-head')?.querySelector('h3')?.textContent || ''} 移到第 ${place} 個`);
  });
  // #246: this CLI's row of the CLI table, in words: the same row every menu of models, levels and access is made from.
  function cliTableRows(row) {
    if (!row) return '';
    const names = (list, ids) => ids.map(id => list.find(x => x.id === id)?.name || id).join('、');
    const rows = [['型號', row.modelsHow], ['思考強度', row.efforts.length > 1 ? names(efforts(), row.efforts) : '不能調整。' + (row.effortNote || '')],
      ['先規劃（只讀）', row.readOnly ? '可以' : '不支援'], ['存取範圍', row.gated ? '整台 Mac（重要動作先問你）' : names(accessChoices(), row.access)],
      ['原生工具', row.nativeTools ? '保留這一家自己的工具' : '沒有'], ['Zook 工具', row.zookTools ? '可以用（Skills、連接器、記憶、排程…）' : '只能純對話'], ['額度', row.quotaHow]];
    return `<div class="detail-rows cli-table">${rows.map(([k, v]) => `<div><span>${k}</span><b>${esc(v)}</b></div>`).join('')}</div>`;
  }
  // 詳細: everything about one account that is not about what is left.
  function accountDetail(id, account) {
    const p = (state.accounts?.providers || []).find(x => x.id === id);
    if (!p) return;
    const a = account ? (p.profiles || []).find(x => x.id === account) : null, who = a || p;
    if (account && !a) return;
    const [cls, label] = !a && p.issue ? ['warn', '無法使用'] : ACCOUNT_BADGE[who.status] || ACCOUNT_BADGE.unknown;
    const rows = [['登入狀態', `<span class="pill ${cls}">${label}</span>`], ['方式', esc(a?.type === 'key' ? 'API 金鑰' : who.method || '—')], ['方案', esc((who.plan || '').toUpperCase() || '—')], ['帳號', esc(who.email || '—')], ...(who.workspace ? [['工作區', esc(who.workspace)]] : []), ['綁定 Bot', boundBots(p, a).length + ' 個']];
    const v = p.version, upToDate = v && v.current && v.latest && !v.updateAvailable;
    const version = `${v?.current ? '版本 ' + esc(v.current) : '版本未知'}${v?.updateAvailable ? ` <span class="pill warn">有新版 ${esc(v.latest)}</span>` : upToDate ? ' <span class="pill ok">已是最新版</span>' : v?.error ? ` <span class="muted">${esc(v.error)}</span>` : ''}`;
    const install = p.canInstall && !(upToDate && p.installed) ? `<button class="${v?.updateAvailable ? 'primary' : 'secondary'}" data-action="provider-install" data-id="${esc(p.id)}" data-command="${esc(p.installed && p.canUpdate ? '' : p.installCommand)}">${v?.updateAvailable ? `更新到 ${esc(v.latest)}` : p.canUpdate ? '檢查並更新' : '重新安裝'}</button>` : '';
    const abilities = (p.abilities || []).length ? `<div class="ability-chips">${p.abilities.map(x => `<span class="${x.state === 'broken' ? 'off' : ''}" title="${x.state === 'broken' ? '這個版本暫時無法使用' : '可以使用'}">${x.state === 'broken' ? '✕' : '✓'} ${esc(x.name)}</span>`).join('')}</div>` : '<p class="muted small">沒有能力資料。</p>';
    const notes = [!p.tools ? '這個 CLI 只能純對話，不能使用 Zook 的工具。' : '', !(p.loginMethods || []).length && !p.terminalLogin && p.loginNote ? p.loginNote : ''].filter(Boolean).map(n => `<p class="muted small">${esc(n)}</p>`).join('');
    const manage = a ? `<button class="link danger" data-action="profile-delete" data-id="${esc(p.id)}" data-account="${esc(a.id)}" data-name="${esc(a.name)}">移除帳號</button>` : `${p.custom ? `<button class="secondary" data-action="provider-edit" data-id="${esc(p.id)}">編輯設定</button>` : ''}${p.status === 'logged_in' && p.canLogout ? `<button class="link danger" data-action="account-logout" data-id="${esc(p.id)}">登出</button>` : ''}${p.removable ? `<button class="link danger" data-action="provider-remove" data-id="${esc(p.id)}">從 Zook 移除</button>` : ''}`;
    modal(`${cliShort(p)}${a ? '（' + a.name + '）' : ''}`, `<div class="modal-body account-detail"><p class="muted small">登入由各家官方 CLI 完成，Zook 不讀取帳密。</p>${!a && p.issue ? `<p class="detail-issue">${esc(p.issue)}</p>` : ''}${!a && (p.changed || []).length ? `<p class="detail-issue">這個版本有變動，暫時關閉：${esc(p.changed.join('、'))}</p>` : ''}<div class="detail-rows">${rows.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join('')}</div>${loginButtons(p, a) ? `<div class="card-actions">${loginButtons(p, a)}</div>` : ''}<h3 class="modal-sub">版本</h3><div class="detail-version">${version}</div>${install ? `<div class="card-actions">${install}</div>` : ''}<h3 class="modal-sub">能力</h3>${abilities}${cliTableRows(p.table)}${notes}${manage ? `<div class="detail-manage">${manage}</div>` : ''}</div>`);
  }
