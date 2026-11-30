  // #370 (replaces #297): 取消, × and Esc close a form window at once and drop what was typed, without asking first.
  // A click outside a form window does nothing (outside any other window it closes it), so a stray click cannot lose a long form. Saving closes it with closeModal() as before.
  function dropModalDrafts() {  // what was typed in a new Bot or knowledge item is given up with the window
    const form = modalRoot.querySelector('form');
    if (form?.id === 'bot-form' && !form.dataset.id) try { sessionStorage.removeItem('swarmr-new-bot-draft'); } catch (_) {}
    if (form?.id === 'note-form' && !form.dataset.id) try { sessionStorage.removeItem('swarmr-know-draft'); } catch (_) {}  // 36c-knowledge.js
  }
  // Before leaving a form window for another (新增帳號, 用一句話建立整個團隊, 返回): true when it may go on.
  async function leaveModalForm() {
    return !modalRoot.querySelector('form[data-busy]');  // being saved: stay until it is done; a new Bot's draft is kept to come back to
  }
  function requestCloseModal() {
    if (modalRoot.querySelector('form[data-busy]')) return;  // being saved: it closes by itself, and giving it up now could not stop it
    dropModalDrafts();
    closeModal();
  }
  // Enter in a field (a Bot's name, a schedule, a conversation's name) does not save and close the window (#20): 儲存 does.
  // A password still goes in with Enter, as a sign-in would.
  document.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229 || e.defaultPrevented) return;
    const el = e.target, form = el.closest?.('.modal form');
    if (!form || el.tagName !== 'INPUT' || /^(checkbox|radio|button|submit|file|range|color|password)$/.test(el.type)) return;
    e.preventDefault();
  });
