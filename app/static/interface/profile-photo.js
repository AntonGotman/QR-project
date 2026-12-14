const photoDialog = document.querySelector("#profile-photo-dialog");
const photoInput = document.querySelector("#profile-photo-file");
for (const opener of document.querySelectorAll("[data-open-photo]")) {
  opener.addEventListener("click", () => photoDialog.showModal());
}
photoDialog.querySelector("[data-close-photo]").addEventListener("click", () => photoDialog.close());

if (photoInput) {
  const clear = document.querySelector("#clear-avatar");
  const remove = photoDialog.querySelector("[data-remove-photo]");
  const preview = photoDialog.querySelector("img");
  const message = photoDialog.querySelector("[role=status]");
  let previewUrl;
  photoDialog.querySelector("[data-choose-photo]").addEventListener("click", () => photoInput.click());

  function updatePhoto() {
    if (photoInput.form.hasAttribute("data-save-immediately")) {
      photoInput.form.requestSubmit();
      return;
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    const file = photoInput.files[0];
    previewUrl = file ? URL.createObjectURL(file) : null;
    preview.hidden = !file;
    if (file) preview.src = previewUrl;
    preview.nextElementSibling.hidden = Boolean(file);
    const avatar = document.querySelector(".profile-photo");
    const previous = avatar.querySelector("img");
    const fallback = avatar.querySelector(".photo-fallback");
    if (previous) previous.remove();
    fallback.hidden = Boolean(file);
    if (file) avatar.prepend(preview.cloneNode());
    remove.disabled = !file;
    message.textContent = "Изменения вступят в силу после сохранения профиля.";
  }

  photoInput.addEventListener("change", () => {
    const file = photoInput.files[0];
    if (!file) return;
    if (file.size > 4 * 1024 * 1024) {
      photoInput.value = "";
      message.textContent = "Выберите фото до 4 МБ.";
      return;
    }
    clear.value = "";
    updatePhoto();
  });
  remove.addEventListener("click", () => {
    photoInput.value = "";
    clear.value = "1";
    updatePhoto();
  });
}
