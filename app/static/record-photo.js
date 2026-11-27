(() => {
  const field = document.querySelector("[data-photo-field]");
  if (!field || !window.URL?.createObjectURL) return;
  const input = field.querySelector('input[type="file"]');
  const current = field.querySelector("[data-photo-current]");
  const preview = field.querySelector("[data-photo-preview]");
  const note = field.querySelector("[data-photo-note]");
  const choose = field.querySelector("[data-photo-choose]");
  const cancel = field.querySelector("[data-photo-cancel]");
  const remove = field.querySelector('input[name="remove_photo"]');
  if (![input,preview,note,choose,cancel].every(Boolean)) return;
  const tr = s => window.uiText?.(s) ?? s;
  let url = null;
  function release() {
    preview.onload = preview.onerror = null;
    preview.hidden = true; preview.removeAttribute("src");
    if (url) URL.revokeObjectURL(url);
    url = null;
  }
  function sync() {
    release(); note.hidden = true; cancel.hidden = !input.files.length;
    if (current) current.hidden = !!remove?.checked;
    const file = input.files[0];
    if (!file) return;
    if (remove) remove.checked = false;
    if (current) current.hidden = false;
    url = URL.createObjectURL(file);
    preview.onload = () => {
      if (current) current.hidden = true;
      preview.hidden = false;
      note.textContent = tr("Новое фото будет сохранено вместе с карточкой.");
      note.hidden = false;
    };
    preview.onerror = () => {
      release(); note.textContent = tr("Не удалось прочитать фотографию.");
      note.hidden = false;
    };
    preview.src = url;
  }
  field.dataset.photoReady = "";
  choose.hidden = false;
  input.accept = "image/jpeg,image/png,image/webp";
  choose.addEventListener("click", () => input.click());
  cancel.addEventListener("click", () => { input.value=""; sync(); choose.focus(); });
  input.addEventListener("change", sync);
  remove?.addEventListener("change", () => { if (remove.checked) input.value=""; sync(); });
  window.addEventListener("pagehide", event => { if (!event.persisted) release(); });
  sync();
})();
