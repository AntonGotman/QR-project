(() => {
  const dialog = document.getElementById("avatar-dialog");
  const open = document.getElementById("avatar-open");
  const close = document.getElementById("avatar-close");
  if (!dialog || !open || !close) return;
  const editor = document.getElementById("avatar-editor");
  const serverErrors = document.getElementById("avatar-server-errors");
  const show = () => {
    if (dialog.open) return;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  };
  open.addEventListener("click", show);
  close.addEventListener("click", () => {
    if (typeof dialog.close === "function") dialog.close();
    else { dialog.removeAttribute("open"); dialog.dispatchEvent(new Event("close")); }
  });
  dialog.addEventListener("click", event => { if (event.target === dialog) { 
    const rect = dialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) close.click();
  } });
  dialog.addEventListener("close", () => open.focus({preventScroll:true}));
  if (!editor) return;
  const input = document.getElementById("id_picture");
  const form = document.getElementById("avatar-upload");
  const preview = document.getElementById("avatar-preview");
  const original = document.getElementById("avatar-original");
  const choose = document.getElementById("avatar-choose");
  const save = document.getElementById("avatar-save");
  const cancel = document.getElementById("avatar-cancel");
  const pending = document.getElementById("avatar-pending");
  const remove = document.getElementById("avatar-remove");
  const removeTrigger = document.getElementById("avatar-remove-trigger");
  const confirm = document.getElementById("avatar-delete-confirm");
  const deleteCancel = document.getElementById("avatar-delete-cancel");
  const error = document.getElementById("avatar-error");
  if (confirm && removeTrigger && deleteCancel) {
    const resetDelete = () => { confirm.hidden = true; removeTrigger.hidden = false; };
    resetDelete(); deleteCancel.hidden = false;
    removeTrigger.addEventListener("click", () => { confirm.hidden=false; removeTrigger.hidden=true; confirm.querySelector('button[type="submit"]')?.focus(); });
    deleteCancel.addEventListener("click", () => { resetDelete(); removeTrigger.focus(); });
    dialog.addEventListener("close", resetDelete);
  }
  if (serverErrors) show();
  if (![input,form,preview,original,choose,save,cancel,pending,error].every(Boolean) || !window.URL?.createObjectURL) return;
  let objectURL = null, valid = false;
  const tr = message => window.uiText?.(message) ?? message;
  function release() {
    preview.onload = preview.onerror = null;
    preview.hidden = true;
    preview.removeAttribute("src");
    if (objectURL) URL.revokeObjectURL(objectURL);
    objectURL = null;
    original.hidden = false;
  }
  function reset() {
    release(); valid = false; input.value = "";
    editor.removeAttribute("data-pending");
    save.hidden = cancel.hidden = pending.hidden = true;
    if (remove) remove.hidden = false;
    if (confirm && removeTrigger) { confirm.hidden = true; removeTrigger.hidden = false; }
    error.hidden = true; error.textContent = "";
  }
  function fail(message) { reset(); error.textContent = tr(message); error.hidden = false; }
  editor.dataset.ready = "";
  choose.hidden = false; save.hidden = true;
  input.required = false;
  choose.addEventListener("click", () => input.click());
  cancel.addEventListener("click", () => { reset(); choose.focus({preventScroll:true}); });
  input.addEventListener("change", () => {
    if (serverErrors) serverErrors.hidden = true;
    release(); valid = false; save.hidden = pending.hidden = true; error.hidden = true;
    const file = input.files[0];
    if (!file) { reset(); return; }
    if (file.size > 5 * 1024 * 1024) { fail("Максимальный размер файла — 5 МБ."); return; }
    if (file.type && !["image/jpeg","image/png","image/webp"].includes(file.type)) {
      fail("Выберите JPEG, PNG или WebP."); return;
    }
    editor.dataset.pending = ""; cancel.hidden = false;
    if (remove) remove.hidden = true;
    objectURL = URL.createObjectURL(file);
    preview.onload = () => {
      if (preview.naturalWidth * preview.naturalHeight > 16000000) {
        fail("Разрешение фотографии слишком велико."); return;
      }
      original.hidden = true; preview.hidden = false;
      valid = true; save.hidden = pending.hidden = false;
    };
    preview.onerror = () => fail("Не удалось прочитать фотографию.");
    preview.src = objectURL;
  });
  form.addEventListener("submit", event => { if (!valid || !input.files.length) event.preventDefault(); });
  dialog.addEventListener("close", reset);
  window.addEventListener("pagehide", event => { if (!event.persisted) release(); });
})();
