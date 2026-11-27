(() => {
  const sound = document.getElementById("ui-sound");
  if (sound) {
    try { sound.checked = localStorage.getItem("qr-scan-sound") !== "off"; } catch {}
    sound.addEventListener("change", () => {
      try { localStorage.setItem("qr-scan-sound", sound.checked ? "on" : "off"); } catch {}
    });
  }
  const language = document.getElementById("ui-language");
  language?.addEventListener("change", () => language.form.requestSubmit());
})();
