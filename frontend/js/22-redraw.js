  // The page is drawn again as a whole (render, 20-models.js) whenever something changes, also while the user is in the middle of
  // something. A redraw nobody asked for (render(true)) waits while an input method is composing, while the button is held down, and
  // while words of the conversation are selected; it is made once that ends. Opening another page or conversation never waits.
  const HOLD_MOST = 60000;  // words half composed, a press or a selection left behind do not keep a new reply or a 待核准 card out of sight for longer
  const hold = {composing: null, composed: 0, pressed: 0, selected: 0, acted: false, pending: false, timer: 0};
  let drawing = false;  // true while the page is being replaced (drawPage)
  function chatSelected() {
    const s = window.getSelection?.(), box = $('#conversation');
    return !!s && !s.isCollapsed && !!box && !!String(s).trim() && [s.anchorNode, s.focusNode].some(n => box.contains(n));
  }
  function holding(now = Date.now()) {
    return !!hold.composing?.isConnected && now - hold.composed < HOLD_MOST || now - hold.pressed < HOLD_MOST || !hold.acted && now - hold.selected < HOLD_MOST && chatSelected();
  }
  function holdRedraw() {
    hold.pending = holding();
    if (hold.pending) redrawLater(HOLD_MOST);
    return hold.pending;
  }
  function redrawLater(ms = 0) {  // after the click or the key that ended it has been handled
    clearTimeout(hold.timer);
    hold.timer = setTimeout(() => { if (hold.pending) render(true); }, ms);
  }
  for (const type of ['compositionstart', 'compositionupdate']) document.addEventListener(type, e => { if (app.contains(e.target)) { hold.composing = e.target; hold.composed = Date.now(); } }, true);
  document.addEventListener('compositionend', e => {
    hold.composing = null;
    // Search boxes and settings leave half-composed words alone; they get the finished ones here.
    setTimeout(() => { if (e.target.isConnected) e.target.dispatchEvent(new Event('input', {bubbles: true})); if (hold.pending) redrawLater(); });
  }, true);
  document.addEventListener('focusout', e => { if (!drawing && hold.composing === e.target) { hold.composing = null; if (hold.pending) redrawLater(); } }, true);
  document.addEventListener('pointerdown', e => { if (e.button === 0 && app.contains(e.target)) hold.pressed = Date.now(); }, true);
  const released = () => { hold.pressed = 0; if (hold.pending) redrawLater(); };
  for (const type of ['pointerup', 'pointercancel', 'contextmenu', 'dragstart']) document.addEventListener(type, released, true);
  window.addEventListener('blur', released);
  document.addEventListener('selectionchange', () => { hold.selected = Date.now(); hold.acted = false; if (hold.pending && !holding()) redrawLater(); });
  // What the user does next is drawn at once, selection or not.
  for (const type of ['click', 'submit', 'change', 'input']) document.addEventListener(type, e => { if (type !== 'click' || e.target.closest?.('button, a, input, label, summary')) hold.acted = true; }, true);  // letting go after selecting is a click, too
  for (const type of ['drop', 'dragend']) document.addEventListener(type, () => { hold.acted = true; }, true);  // files dropped, a Bot moved in the list
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !e.isComposing && e.keyCode !== 229) hold.acted = true; }, true);  // closes a menu or a panel

  // Taking the old page away makes the browser report the field being typed in as changed and left: nobody did that, so nothing is saved.
  for (const type of ['change', 'focusout']) document.addEventListener(type, e => { if (drawing) e.stopImmediatePropagation(); }, true);
  function drawPage(html) {
    drawing = true;
    try { app.innerHTML = html; } finally { drawing = false; }
  }

  // Esc that only closes an input method's list of words closes nothing else.
  window.addEventListener('keydown', e => { if (e.key === 'Escape' && (e.isComposing || e.keyCode === 229)) e.stopImmediatePropagation(); }, true);

  // What is typed and not sent belongs to its conversation, and stays in this window through a reload, like its files (30-pages.js).
  const DRAFT_STORE = 'zook-drafts';
  if (!state.drafts) { state.drafts = {}; try { state.drafts = JSON.parse(sessionStorage.getItem(DRAFT_STORE) || '{}') || {}; } catch (_) {} }
  function keepDraft() {
    const input = $('#chat-input');
    if (!input || !state.draftKey || (state.drafts[state.draftKey] || '') === input.value) return;
    if (input.value) state.drafts[state.draftKey] = input.value; else delete state.drafts[state.draftKey];
    try { sessionStorage.setItem(DRAFT_STORE, JSON.stringify(state.drafts)); } catch (_) {}
  }
  function showDraft(cursor) {
    const input = $('#chat-input'), before = state.draftKey;
    state.draftKey = input ? pendingKey() : '';
    if (!input) return;
    input.value = String(state.drafts[state.draftKey] || '');
    updateInputMirror();
    if (!cursor) return;
    const end = input.value.length, at = before === state.draftKey ? cursor : [end, end];
    input.focus(); input.setSelectionRange(at[0], at[1]);
  }
  document.addEventListener('input', e => { if (e.target.id === 'chat-input') keepDraft(); });
  window.addEventListener('pagehide', keepDraft);

  // The control in use keeps the keyboard when the page is drawn again, instead of it going back to the top: a menu or a switch, a
  // field with what is typed in it and the cursor, and, when the keyboard is being used, a button.
  function fieldKey(a) {
    if (!a.matches?.('input:not([type=hidden]):not([type=checkbox]):not([type=file]), textarea')) return '';
    return a.id ? '#' + CSS.escape(a.id) : a.dataset.answerDraft ? `[data-answer-draft="${CSS.escape(a.dataset.answerDraft)}"]` : a.dataset.remoteRelay !== undefined ? '[data-remote-relay]'
      : a.name && a.form?.id ? `#${CSS.escape(a.form.id)} [name="${CSS.escape(a.name)}"]` : '';
  }
  function focusedControl() {
    const a = document.activeElement;
    if (!a || a === document.body) return null;
    const dd = a.closest?.('.dd');
    if (dd) { const name = dd.querySelector('input[type=hidden]')?.name; return name ? {dd: name} : null; }
    if (a.matches?.('.switch') && a.getAttribute('aria-label')) return {sw: a.getAttribute('aria-label')};
    if (a.id === 'chat-input') return null;  // showDraft
    const field = fieldKey(a);
    if (field) return {field, value: a.value, drawn: a.defaultValue, at: [a.selectionStart, a.selectionEnd]};
    if (a.matches?.('button[data-action]:focus-visible')) return {field: 'button' + [...a.attributes].filter(x => x.name.startsWith('data-')).map(x => `[${x.name}="${CSS.escape(x.value)}"]`).join('')};  // all it says about itself: the same button of another card is not it
    return null;
  }
  function restoreControlFocus(k) {
    if (!k || (document.activeElement && document.activeElement !== document.body)) return;
    const el = k.dd ? [...document.querySelectorAll('.dd > input[type=hidden]')].find(i => i.name === k.dd)?.closest('.dd').querySelector('.dd-btn')
      : k.field ? app.querySelector(k.field) : [...document.querySelectorAll('.switch')].find(x => x.getAttribute('aria-label') === k.sw);
    el?.focus({preventScroll: true});
    if (!el || k.value === undefined) return;
    if (k.drawn === el.defaultValue && el.value !== k.value) keepTyped(el, k.value);  // the page itself has nothing newer to show in it
    try { el.setSelectionRange(k.at[0], k.at[1]); } catch (_) {}
  }
  // The browser does not count words put back as typed, so leaving the field says it changed when the browser does not.
  function keepTyped(el, value) {
    let told = false;
    el.value = value;
    el.addEventListener('change', () => { told = true; }, {once: true});
    el.addEventListener('focusout', () => { if (!told && !drawing && el.value !== el.defaultValue) el.dispatchEvent(new Event('change', {bubbles: true})); }, {once: true});
  }

  // A conversation has a heading for screen readers, as every other page has; an empty one already shows its own.
  function chatHeading() {
    const name = activeGroup()?.name || activeBot()?.name, head = state.page === 'chat' && name && !$('.main h1') && $('.main-header');
    if (head) head.insertAdjacentHTML('beforebegin', `<h1 class="sr-only">${esc(name)}</h1>`);
  }
