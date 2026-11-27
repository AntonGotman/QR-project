(() => {
  let value = "light";
  try { value = localStorage.getItem("qr-ui-theme") || "light"; } catch {}
  if (!["light","dark","system"].includes(value)) value = "light";
  const media = matchMedia("(prefers-color-scheme: dark)");
  function apply() {
    document.documentElement.dataset.theme = value === "system" ? (media.matches ? "dark" : "light") : value;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", document.documentElement.dataset.theme === "dark" ? "#171522" : "#5548c8");
  }
  apply();
  let scale = "normal";
  try { scale = localStorage.getItem("qr-ui-scale") || "normal"; } catch {}
  if (!["normal","large","larger"].includes(scale)) scale = "normal";
  document.documentElement.dataset.uiScale = scale;
  media.addEventListener?.("change", apply);
  document.addEventListener("DOMContentLoaded", () => {
    const size = document.getElementById("ui-scale");
    if (size) {
      size.value = scale; size.dispatchEvent(new Event("indigo:refresh"));
      size.addEventListener("change", () => {
        scale = size.value; document.documentElement.dataset.uiScale = scale;
        try { localStorage.setItem("qr-ui-scale", scale); } catch {}
      });
    }
    const field = document.getElementById("ui-theme");
    if (!field) return;
    field.value = value;
    field.dispatchEvent(new Event("indigo:refresh"));
    field.addEventListener("change", () => { value = field.value; try { localStorage.setItem("qr-ui-theme", value); } catch {} apply(); });
  });
})();
