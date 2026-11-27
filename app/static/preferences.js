(() => {
  const sound = document.getElementById("ui-sound");
  if (sound) {
    try { sound.checked = localStorage.getItem("qr-scan-sound") !== "off"; } catch {}
    sound.addEventListener("change", () => {
      try { localStorage.setItem("qr-scan-sound", sound.checked ? "on" : "off"); } catch {}
    });
  }
  for (const language of document.querySelectorAll("#ui-language, [data-language-picker]")) {
    language.addEventListener("change", () => language.form.requestSubmit());
  }
})();
