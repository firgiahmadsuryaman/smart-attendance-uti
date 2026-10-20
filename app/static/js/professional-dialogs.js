/* Smart Attendance UTI — custom confirmation modal and styled notices.
   Supports data-confirm attributes and inline onclick/onsubmit confirm() handlers. */
(() => {
  'use strict';
  if (window.__saProfessionalDialogsLoaded) return;
  window.__saProfessionalDialogsLoaded = true;

  const SVG = {
    question: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M9.6 9a2.5 2.5 0 0 1 4.8.8c0 1.8-2.4 2.2-2.4 3.8"></path><path d="M12 17h.01"></path></svg>',
    danger: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 22 20H2L12 3Z"></path><path d="M12 9v4"></path><path d="M12 17h.01"></path></svg>',
    info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M12 11v5"></path><path d="M12 7h.01"></path></svg>'
  };

  let replayDepth = 0;
  const nativeConfirm = window.confirm.bind(window);
  let activeOverlay = null;
  let toastStack = null;

  function text(value) { return String(value == null ? '' : value).trim(); }
  function hasConfirmCode(value) { return /\bconfirm\s*\(/i.test(value || ''); }
  function messageFromInline(value) {
    if (!value) return '';
    const match = value.match(/\bconfirm\s*\(\s*(['"])((?:\\.|(?!\1)[\s\S])*)\1\s*\)/i);
    if (!match) return 'Apakah Anda yakin ingin melanjutkan tindakan ini?';
    return match[2].replace(/\\(['"\\])/g, '$1').replace(/\\n/g, '\n');
  }
  function dangerFor(message, element) {
    const label = `${message} ${element?.textContent || ''} ${element?.className || ''}`.toLowerCase();
    return /tolak|hapus|delete|reject|remove|logout|log out|keluar|batalkan|batalkan|nonaktif|reset permanen/.test(label)
      || /btn-danger|text-danger|outline-danger/.test(String(element?.className || ''));
  }
  function primaryLabel(message, element, danger) {
    const label = `${message} ${element?.textContent || ''}`.toLowerCase();
    if (/setujui|approve|approved/.test(label)) return 'Ya, setujui';
    if (/tolak|reject/.test(label)) return 'Ya, tolak';
    if (/hapus|delete|remove/.test(label)) return 'Ya, hapus';
    if (/keluar|logout|log out/.test(label)) return 'Ya, keluar';
    if (danger) return 'Ya, lanjutkan';
    return 'Ya, lanjutkan';
  }

  function closeDialog(accepted) {
    if (!activeOverlay) return;
    const current = activeOverlay;
    activeOverlay = null;
    document.removeEventListener('keydown', current.keyHandler, true);
    current.overlay.remove();
    if (current.previousFocus?.isConnected && typeof current.previousFocus.focus === 'function') {
      current.previousFocus.focus({preventScroll: true});
    }
    current.resolve(accepted);
  }

  function showDialog(message, options = {}) {
    if (activeOverlay) closeDialog(false);
    const isAlert = options.type === 'alert';
    const danger = !isAlert && !!options.danger;
    const previousFocus = document.activeElement;
    const overlay = document.createElement('div');
    overlay.className = 'sa-dialog-overlay';
    overlay.setAttribute('role', 'presentation');

    const dialog = document.createElement('section');
    dialog.className = `sa-dialog${danger ? ' is-danger' : ''}`;
    dialog.setAttribute('role', isAlert ? 'alertdialog' : 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-labelledby', 'sa-dialog-title');
    dialog.setAttribute('aria-describedby', 'sa-dialog-message');

    const iconType = danger ? 'danger' : (isAlert ? 'info' : 'question');
    const title = isAlert ? 'Informasi' : (options.title || 'Konfirmasi tindakan');
    const heading = document.createElement('div');
    heading.className = 'sa-dialog-header';
    const icon = document.createElement('div');
    icon.className = 'sa-dialog-icon';
    icon.innerHTML = SVG[iconType];
    const headingText = document.createElement('div');
    headingText.className = 'sa-dialog-heading';
    const titleNode = document.createElement('h2');
    titleNode.className = 'sa-dialog-title';
    titleNode.id = 'sa-dialog-title';
    titleNode.textContent = title;
    const subtitle = document.createElement('p');
    subtitle.className = 'sa-dialog-subtitle';
    subtitle.textContent = isAlert ? 'Pesan dari Smart Attendance UTI' : 'Periksa kembali sebelum melanjutkan.';
    headingText.append(titleNode, subtitle);
    heading.append(icon, headingText);

    const body = document.createElement('div');
    body.className = 'sa-dialog-message';
    body.id = 'sa-dialog-message';
    body.textContent = text(message) || (isAlert ? 'Tidak ada keterangan tambahan.' : 'Apakah Anda yakin ingin melanjutkan tindakan ini?');

    const actions = document.createElement('div');
    actions.className = 'sa-dialog-actions';
    let cancelButton = null;
    if (!isAlert) {
      cancelButton = document.createElement('button');
      cancelButton.type = 'button';
      cancelButton.className = 'sa-dialog-btn sa-dialog-btn-cancel';
      cancelButton.textContent = 'Batal';
      cancelButton.addEventListener('click', () => closeDialog(false));
      actions.appendChild(cancelButton);
    }
    const confirmButton = document.createElement('button');
    confirmButton.type = 'button';
    confirmButton.className = `sa-dialog-btn sa-dialog-btn-primary${isAlert ? ' sa-dialog-btn-single' : ''}`;
    confirmButton.textContent = isAlert ? 'Mengerti' : (options.confirmText || 'Ya, lanjutkan');
    confirmButton.addEventListener('click', () => closeDialog(true));
    actions.appendChild(confirmButton);

    dialog.append(heading, body, actions);
    overlay.appendChild(dialog);
    overlay.addEventListener('click', event => { if (event.target === overlay && !isAlert) closeDialog(false); });
    document.body.appendChild(overlay);

    const keyHandler = event => {
      if (!activeOverlay || activeOverlay.overlay !== overlay) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        closeDialog(false);
      } else if (event.key === 'Tab') {
        const focusable = Array.from(dialog.querySelectorAll('button:not([disabled])'));
        if (!focusable.length) return;
        const first = focusable[0], last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
    };

    return new Promise(resolve => {
      activeOverlay = {overlay, resolve, previousFocus, keyHandler};
      document.addEventListener('keydown', keyHandler, true);
      (isAlert ? confirmButton : cancelButton).focus({preventScroll: true});
    });
  }

  function withApprovedReplay(callback) {
    replayDepth += 1;
    const previousConfirm = window.confirm;
    window.confirm = function approvedNativeConfirm() {
      if (replayDepth > 0) return true;
      return nativeConfirm.apply(window, arguments);
    };
    try { callback(); }
    finally {
      replayDepth = Math.max(0, replayDepth - 1);
      window.confirm = previousConfirm;
    }
  }

  function findInlineConfirmElement(start, attribute) {
    let element = start;
    while (element && element !== document.documentElement) {
      const handler = element.getAttribute && element.getAttribute(attribute);
      if (hasConfirmCode(handler)) return {element, message: messageFromInline(handler)};
      if (element.tagName === 'FORM' || element.tagName === 'BODY') break;
      element = element.parentElement;
    }
    return null;
  }

  function clickConfirmationTarget(start) {
    const explicit = start.closest && start.closest('[data-confirm]');
    if (explicit && explicit.tagName !== 'FORM') {
      return {element: explicit, message: explicit.getAttribute('data-confirm') || 'Apakah Anda yakin ingin melanjutkan tindakan ini?', attribute: 'data-confirm'};
    }
    return findInlineConfirmElement(start, 'onclick');
  }

  function handleClick(event) {
    if (replayDepth > 0 || event.defaultPrevented || !(event.target instanceof Element)) return;
    const element = event.target;
    const info = clickConfirmationTarget(element);
    if (!info) return;
    // A form-level data-confirm is handled by the submit capture listener.
    if (info.element.tagName === 'FORM') return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const danger = dangerFor(info.message, info.element);
    showDialog(info.message, {danger, confirmText: primaryLabel(info.message, info.element, danger)}).then(accepted => {
      if (!accepted || !info.element.isConnected) return;
      if (info.attribute === 'data-confirm') info.element.removeAttribute('data-confirm');
      withApprovedReplay(() => info.element.click());
      if (info.attribute === 'data-confirm' && info.element.isConnected) {
        window.setTimeout(() => info.element.setAttribute('data-confirm', info.message), 0);
      }
    });
  }

  function handleSubmit(event) {
    if (replayDepth > 0 || event.defaultPrevented) return;
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    const explicit = form.hasAttribute('data-confirm');
    const inlineHandler = form.getAttribute('onsubmit');
    if (!explicit && !hasConfirmCode(inlineHandler)) return;
    const message = explicit ? form.getAttribute('data-confirm') : messageFromInline(inlineHandler);
    event.preventDefault();
    event.stopImmediatePropagation();
    const danger = dangerFor(message, event.submitter || form);
    const submitter = event.submitter;
    showDialog(message, {danger, confirmText: primaryLabel(message, submitter || form, danger)}).then(accepted => {
      if (!accepted || !form.isConnected) return;
      if (explicit) form.removeAttribute('data-confirm');
      withApprovedReplay(() => {
        if (typeof form.requestSubmit === 'function') {
          try { submitter ? form.requestSubmit(submitter) : form.requestSubmit(); }
          catch (_) { form.requestSubmit(); }
        } else {
          form.submit();
        }
      });
      if (explicit && form.isConnected) window.setTimeout(() => form.setAttribute('data-confirm', message), 0);
    });
  }

  function ensureToastStack() {
    if (toastStack && toastStack.isConnected) return toastStack;
    toastStack = document.createElement('div');
    toastStack.className = 'sa-toast-stack';
    toastStack.setAttribute('aria-live', 'polite');
    toastStack.setAttribute('aria-relevant', 'additions text');
    document.body.appendChild(toastStack);
    return toastStack;
  }

  function showToast(message) {
    const stack = ensureToastStack();
    const toast = document.createElement('div');
    toast.className = 'sa-toast';
    toast.setAttribute('role', 'status');
    const icon = document.createElement('div');
    icon.className = 'sa-toast-icon';
    icon.innerHTML = SVG.info;
    const content = document.createElement('div');
    content.className = 'sa-toast-content';
    const title = document.createElement('div');
    title.className = 'sa-toast-title';
    title.textContent = 'Informasi';
    const body = document.createElement('p');
    body.className = 'sa-toast-message';
    body.textContent = text(message) || 'Tidak ada keterangan tambahan.';
    content.append(title, body);
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'sa-toast-close';
    close.setAttribute('aria-label', 'Tutup pemberitahuan');
    close.innerHTML = '&times;';
    close.addEventListener('click', () => toast.remove());
    toast.append(icon, content, close);
    stack.appendChild(toast);
    window.setTimeout(() => { if (toast.isConnected) toast.remove(); }, 6500);
  }

  // Browser-native alert() becomes a polished, non-blocking notice.
  window.alert = showToast;
  document.addEventListener('click', handleClick, true);
  document.addEventListener('submit', handleSubmit, true);
})();
