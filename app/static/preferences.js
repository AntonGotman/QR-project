(() => {
  const sound = document.getElementById("ui-sound");
  if (sound) {
    try { sound.checked = localStorage.getItem("qr-scan-sound") !== "off"; } catch {}
    sound.addEventListener("change", () => {
      try { localStorage.setItem("qr-scan-sound", sound.checked ? "on" : "off"); } catch {}
    });
  }
  const vibration = document.getElementById("ui-vibration");
  if (vibration) {
    try { vibration.checked = localStorage.getItem("qr-scan-vibration") !== "off"; } catch {}
    vibration.addEventListener("change", () => { try { localStorage.setItem("qr-scan-vibration", vibration.checked ? "on" : "off"); } catch {} });
  }
  const guestSwitch = document.getElementById("auth-language");
  if (guestSwitch) {
    const form = guestSwitch.form;
    const field = form.elements.language;
    const error = document.querySelector(".auth-language-error");
    let pending = false;
    function applyLanguage(lang) {
      document.documentElement.lang = lang;
      window.uiDictionary = lang === "en" ? (window.uiEnglish || {}) : {};
      for (const node of document.querySelectorAll("[data-lang-ru][data-lang-en]")) {
        node.textContent = lang === "en" ? node.dataset.langEn : node.dataset.langRu;
      }
      guestSwitch.setAttribute("aria-checked", String(lang === "en"));
      field.value = lang === "en" ? "ru" : "en";
      const heading = document.querySelector(".auth-heading h1");
      if (heading) document.title = heading.textContent.trim() + " " + (window.uiText?.("· QR-учёт") ?? "· QR-учёт");
      document.dispatchEvent(new Event("ui-language-change"));
    }
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (pending) return;
      const previous = document.documentElement.lang === "en" ? "en" : "ru";
      const next = field.value;
      const data = new FormData(form);
      pending = true;
      guestSwitch.setAttribute("aria-busy", "true");
      guestSwitch.disabled = true;
      if (error) error.hidden = true;
      applyLanguage(next);
      try {
        const response = await fetch(form.action, {
          method:"POST", body:data, credentials:"same-origin", redirect:"error",
          headers:{"Accept":"application/json"}, cache:"no-store"
        });
        if (!response.ok || (await response.json()).language !== next) throw new Error("Language not saved");
      } catch {
        applyLanguage(previous);
        if (error) error.hidden = false;
      } finally {
        pending = false;
        guestSwitch.disabled = false;
        guestSwitch.removeAttribute("aria-busy");
      }
    });
  }
  for (const language of document.querySelectorAll("#ui-language")) {
    language.addEventListener("change", () => language.form.requestSubmit());
  }
})();
