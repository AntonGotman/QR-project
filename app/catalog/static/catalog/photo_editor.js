const editor = document.querySelector(".photo-editor");
const file = editor.querySelector('input[type="file"]');
const acceptedFormats = file.accept;
const remove = editor.querySelector('input[type="checkbox"]');
const preview = editor.querySelector("img");
const original = preview.getAttribute("src");
const choose = editor.querySelector("[data-choose]");
const camera = editor.querySelector("[data-camera]");
const reset = editor.querySelector("[data-reset]");
const message = editor.querySelector('[role="status"]');
let temporaryUrl;

function showSelection() {
  if (temporaryUrl) URL.revokeObjectURL(temporaryUrl);
  const selected = file.files[0];
  temporaryUrl = selected ? URL.createObjectURL(selected) : null;
  const source = temporaryUrl || original;
  if (source) preview.src = source;
  else preview.removeAttribute("src");
  preview.hidden = !source || remove?.checked;
  reset.hidden = !selected;
  choose.querySelector("span").textContent = source && !preview.hidden ? "Заменить фото" : "Выбрать файл";
  message.textContent = remove?.checked ? "Фотография будет удалена при сохранении." : "";
}

file.hidden = true;
editor.querySelector(".action-row").hidden = false;
camera.hidden = !("capture" in file);
choose.addEventListener("click", () => {
  file.accept = acceptedFormats;
  file.removeAttribute("capture");
  file.click();
});
camera.addEventListener("click", () => {
  file.accept = "image/*";
  file.setAttribute("capture", "environment");
  file.click();
});
file.addEventListener("change", () => {
  if (remove && file.files.length) remove.checked = false;
  if (file.files[0]?.size > Number(file.dataset.limit)) {
    file.value = "";
    showSelection();
    message.textContent = "Выберите фото до 4 МБ.";
    return;
  }
  showSelection();
});
reset.addEventListener("click", () => {
  file.value = "";
  showSelection();
  choose.focus();
});
remove?.addEventListener("change", () => {
  file.value = "";
  showSelection();
});
preview.addEventListener("error", () => {
  preview.hidden = true;
  message.textContent = "Не удалось показать фотографию. Выберите другой файл.";
});
showSelection();
