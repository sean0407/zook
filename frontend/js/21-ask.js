  // A question asked on the page itself, never the browser's own confirm box: it does not show in the built-in browser or some
  // embedded views, so pressing 刪除 there did nothing at all (#175, #192). It sits above any open window (the Bot form stays as it was),
  // and Esc, a click outside it and 取消 all mean no.
  //   lines: what goes away, whether it can be brought back, what else changes; each a line of plain text.
  //   keep:  the other button (取消; 「繼續編輯」 when a window with changes is about to close).
  //   run:   the work itself, done while the dialog shows 刪除中… (working) with both buttons off, so a second press sends nothing twice.
  //          It closes when it worked. When it did not, the reason stays inside the question (a toast after it closed looked like
  //          nothing happened, #339①) and only 取消 is left: the promise then resolves false.
  // Resolves true when the person said yes (after run, when given), false for the other button, null when it was only closed.
  function ask({title, lines = [], ok = '刪除', keep = '取消', danger = true, run = null, working = ok + '中…'}) {
    $('#ask-root')?.dispatchEvent(new Event('ask-cancel'));  // only one question at a time; an older one counts as no
    const back = document.activeElement, root = document.createElement('div');
    root.id = 'ask-root';
    root.innerHTML = `<div class="modal-overlay ask-overlay"><section class="modal ask" role="alertdialog" aria-modal="true" aria-labelledby="ask-title" aria-describedby="ask-body"><div class="modal-head"><h2 id="ask-title">${esc(title)}</h2></div><div class="modal-body" id="ask-body">${lines.filter(Boolean).map(x => `<p>${esc(x)}</p>`).join('')}</div><div class="modal-foot"><button type="button" class="secondary" data-ask="no">${esc(keep)}</button><button type="button" class="${danger ? 'danger-btn' : 'primary'}" data-ask="yes">${esc(ok)}</button></div></section></div>`;
    document.body.appendChild(root);
    const yes = root.querySelector('[data-ask="yes"]'), no = root.querySelector('[data-ask="no"]');
    (danger ? no : yes).focus();  // Enter on a delete question keeps things as they are
    return new Promise(resolve => {
      let busy = false;
      const close = () => { document.removeEventListener('keydown', keys, true); root.remove(); if (back?.isConnected) back.focus?.(); };
      const cancel = pressed => { if (busy) return; close(); resolve(pressed === true ? false : null); };
      const keys = e => {  // ahead of the page's own keys: Esc must not also close the window underneath
        if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); cancel(); }
        else if (e.key === 'Tab') { e.preventDefault(); e.stopImmediatePropagation(); (document.activeElement === yes || !yes.isConnected ? no : yes).focus(); }
        else if (e.key === 'Enter' && !e.isComposing) e.stopImmediatePropagation();  // the button in focus takes it; nothing else does
      };
      document.addEventListener('keydown', keys, true);
      root.addEventListener('ask-cancel', cancel);
      root.addEventListener('click', async e => {
        e.stopPropagation();
        if (e.target.classList.contains('ask-overlay') || e.target === no) return cancel(e.target === no);
        if (e.target !== yes || busy) return;
        if (!run) { close(); return resolve(true); }
        busy = true; yes.disabled = no.disabled = true; yes.textContent = working; root.querySelector('.ask').setAttribute('aria-busy', 'true');
        try { await run(); close(); resolve(true); }
        catch (err) {
          busy = false; no.disabled = false; no.textContent = '關閉'; yes.remove(); no.focus(); root.querySelector('.ask').removeAttribute('aria-busy');
          root.querySelector('#ask-body').insertAdjacentHTML('beforeend', `<p class="ask-error" role="alert">${esc(err.message || '沒有成功，請再試一次。')}</p>`);
        }
      });
    });
  }
