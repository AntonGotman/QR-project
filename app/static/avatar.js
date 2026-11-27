const input = document.querySelector("#id_picture");
const preview = document.querySelector("#avatar-preview");
input.addEventListener("change", () => {
  if (preview.src) URL.revokeObjectURL(preview.src);
  const file = input.files[0];
  preview.hidden = true;
  preview.removeAttribute("src");
  if (file && file.size <= 5 * 1024 * 1024 && ["image/png","image/jpeg","image/webp"].includes(file.type)) {
    preview.onload = () => { preview.hidden = false; };
    preview.src = URL.createObjectURL(file);
  }
});
