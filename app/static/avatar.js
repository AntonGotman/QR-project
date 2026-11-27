(() => {
  const editor = document.getElementById("avatar-editor");
  const input = document.getElementById("id_picture");
  const form = document.getElementById("avatar-upload");
  const preview = document.getElementById("avatar-preview");
  const current = document.getElementById("avatar-current");
  const choose = document.getElementById("avatar-choose");
  const save = document.getElementById("avatar-save");
  const cancel = document.getElementById("avatar-cancel");
  const pending = document.getElementById("avatar-pending");
  const remove = document.getElementById("avatar-remove");
  const error = document.getElementById("avatar-error");
  const serverErrors = document.getElementById("avatar-server-errors");
  if (![editor,input,form,preview,current,choose,save,cancel,pending,error].every(Boolean) || !window.URL?.createObjectURL) return;
  let objectURL = null;
  let valid = false;
  const tr = message => window.uiText?.(message) ?? message;
  function release() {
    preview.onload = preview.onerror = null;
    preview.hidden = true;
    preview.removeAttribute("src");
    if (objectURL) URL.revokeObjectURL(objectURL);
    objectURL = null;
    current.hidden = false;
  }
  function reset() {
    release(); valid = false; input.value = "";
    editor.removeAttribute("data-pending");
    save.hidden = cancel.hidden = pending.hidden = true;
    if (remove) remove.hidden = false;
    error.hidden = true; error.textContent = "";
  }
  function fail(message) { reset(); error.textContent = tr(message); error.hidden = false; }
  editor.dataset.ready = "";
  choose.hidden = false; save.hidden = true;
  // Do not hide a native required control until it has been enhanced.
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
    editor.dataset.pending = "";
    cancel.hidden = false;
    if (remove) remove.hidden = true;
    objectURL = URL.createObjectURL(file);
    preview.onload = () => {
      if (preview.naturalWidth * preview.naturalHeight > 16000000) {
        fail("Разрешение фотографии слишком велико."); return;
      }
      current.hidden = true; preview.hidden = false;
      valid = true; save.hidden = pending.hidden = false;
    };
    preview.onerror = () => fail("Не удалось прочитать фотографию.");
    preview.src = objectURL;
  });
  form.addEventListener("submit", event => { if (!valid || !input.files.length) event.preventDefault(); });
  window.addEventListener("pagehide", event => { if (!event.persisted) release(); });
})();
