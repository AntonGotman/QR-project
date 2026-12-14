const photoDialog = document.querySelector("#photo-dialog");
const enlargedPhoto = photoDialog.querySelector("img");
let photoTrigger;

document.addEventListener("click", event => {
  const button = event.target.closest("[data-photo]");
  if (!button) return;
  photoTrigger = button;
  photoDialog.querySelector("h2").textContent = button.querySelector("img").alt;
  enlargedPhoto.src = button.dataset.photo;
  photoDialog.showModal();
});

photoDialog.addEventListener("close", () => {
  enlargedPhoto.removeAttribute("src");
  photoTrigger.focus({ preventScroll: true });
});
