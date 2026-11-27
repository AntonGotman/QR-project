(() => {
  const field = document.querySelector("[data-photo-field]");
  if (!field || !window.URL?.createObjectURL) return;
  const input = field.querySelector('input[type="file"]');
  const current = field.querySelector("[data-photo-current]");
  const preview = field.querySelector("[data-photo-preview]");
  const empty = field.querySelector("[data-photo-empty]");
  const note = field.querySelector("[data-photo-note]");
  const choose = field.querySelector("[data-photo-choose]");
  const cancel = field.querySelector("[data-photo-cancel]");
  const remove = field.querySelector('input[name="remove_photo"]');
  if (![input,preview,empty,note,choose,cancel].every(Boolean)) return;
  const tr = s => window.uiText?.(s) ?? s;
  let url = null;
  function release() {
    preview.onload = preview.onerror = null;
    preview.hidden = true; preview.removeAttribute("src");
    if (url) URL.revokeObjectURL(url);
    url = null;
  }
  function status(message, invalid = false) {
    note.textContent = tr(message);
    note.hidden = !message;
    note.classList.toggle("editor-photo-error", invalid);
    input.setCustomValidity(invalid ? note.textContent : "");
  }
  function fallback() {
    const showSaved = !!current && !remove?.checked;
    if (current) current.hidden = !showSaved;
    empty.hidden = showSaved;
  }
  function sync() {
    release(); status(""); fallback();
    const file = input.files[0];
    cancel.hidden = !file;
    if (!file) {
      if (remove?.checked) status("Фотография будет убрана при сохранении.");
      return;
    }
    if (remove) remove.checked = false;
    fallback();
    if (file.size > 5 * 1024 * 1024) { status("Максимальный размер файла — 5 МБ.", true); return; }
    if (file.type && !["image/jpeg","image/png","image/webp"].includes(file.type)) { status("Выберите JPEG, PNG или WebP.", true); return; }
    status("Проверяем фотографию…", true);
    url = URL.createObjectURL(file);
    preview.onload = () => {
      if (preview.naturalWidth * preview.naturalHeight > 16000000) {
        release(); fallback(); status("Разрешение фотографии слишком велико.", true); return;
      }
      if (current) current.hidden = true;
      empty.hidden = true; preview.hidden = false;
      status("Новое фото будет сохранено вместе с карточкой.");
    };
    preview.onerror = () => { release(); fallback(); status("Не удалось прочитать фотографию.", true); };
    preview.src = url;
  }
  field.dataset.photoReady = "";
  choose.hidden = false;
  input.accept = "image/jpeg,image/png,image/webp";
  choose.addEventListener("click", () => input.click());
  cancel.addEventListener("click", () => { input.value=""; sync(); choose.focus(); });
  input.addEventListener("change", sync);
  input.addEventListener("invalid", event => { event.preventDefault(); choose.focus(); note.hidden=false; });
  remove?.addEventListener("change", () => { if (remove.checked) input.value=""; sync(); });
  window.addEventListener("pagehide", event => { if (!event.persisted) release(); });
  sync();
})();
