// Keep the selected photo in the browser while the server previews the move.
const preview = document.querySelector("#move-preview");
const form = preview.closest("form");
const parent = form.elements.parent;
const signature = form.elements.confirm_move;
const submit = form.querySelector('button[type="submit"]');

function resetPreview() {
  preview.replaceChildren();
  signature.value = "";
  submit.textContent = "Сохранить";
}

parent.addEventListener("change", resetPreview);
form.elements.name.addEventListener("input", resetPreview);
form.addEventListener("submit", async event => {
  if (signature.value || parent.selectedOptions[0].defaultSelected) return;
  if (!form.elements.photo_file.files.length) return;
  event.preventDefault();
  submit.disabled = true;
  const data = new FormData(form);
  data.delete("photo_file");
  try {
    const response = await fetch(form.action, {
      method: "POST", headers: { "X-Place-Preview": "1" }, body: data,
    });
    const doc = new DOMParser().parseFromString(await response.text(), "text/html");
    const summary = doc.querySelector(".place-move");
    if (!summary) {
      HTMLFormElement.prototype.submit.call(form);
      return;
    }
    preview.replaceChildren(summary);
    signature.value = summary.dataset.signature;
    submit.textContent = "Подтвердить перенос";
    summary.focus();
  } catch {
    preview.textContent = "Не удалось проверить перенос. Повторите сохранение.";
  } finally {
    submit.disabled = false;
  }
});
