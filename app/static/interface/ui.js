const navigationDrawer = document.querySelector("#navigation-drawer");
if (navigationDrawer) {
  const opener = document.querySelector("#navigation-open");
  opener.addEventListener("click", () => {
    navigationDrawer.showModal();
    opener.setAttribute("aria-expanded", "true");
    document.querySelector("#navigation-close").focus();
  });
  document.querySelector("#navigation-close").addEventListener("click", () => navigationDrawer.close());
  navigationDrawer.addEventListener("close", () => {
    opener.setAttribute("aria-expanded", "false");
    if (opener.getClientRects().length) opener.focus();
  });
  navigationDrawer.addEventListener("click", (event) => {
    if (event.target !== navigationDrawer) return;
    const rect = navigationDrawer.getBoundingClientRect();
    if (event.clientX < rect.left) navigationDrawer.close();
  });
  matchMedia("(min-width: 821px)").addEventListener("change", (event) => {
    if (event.matches && navigationDrawer.open) navigationDrawer.close();
  });
}

const systemTheme = matchMedia("(prefers-color-scheme: dark)");
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme === "system" ? (systemTheme.matches ? "dark" : "light") : theme;
}
function selectedTheme() {
  const theme = localStorage.getItem("qrtrail-theme");
  return ["dark", "light"].includes(theme) ? theme : "system";
}
applyTheme(selectedTheme());
systemTheme.addEventListener("change", () => applyTheme(selectedTheme()));
const themePicker = document.querySelector("#interface-theme");
if (themePicker) {
  themePicker.value = selectedTheme();
  themePicker.disabled = false;
  themePicker.addEventListener("change", () => {
    localStorage.setItem("qrtrail-theme", themePicker.value);
    applyTheme(themePicker.value);
  });
}

const catalogFilters = document.querySelector("#catalog-filters");
const filterToggle = document.querySelector("#catalog-filter-toggle");
if (catalogFilters && filterToggle) {
  filterToggle.addEventListener("click", () => {
    const expanded = filterToggle.getAttribute("aria-expanded") === "true";
    filterToggle.setAttribute("aria-expanded", String(!expanded));
    catalogFilters.classList.toggle("filters-open", !expanded);
  });
  filterToggle.hidden = false;
}

document.addEventListener("click", async (event) => {
  const copy = event.target.closest("[data-copy]");
  if (copy) {
    try {
      await navigator.clipboard.writeText(copy.dataset.copy);
      copy.classList.add("copied");
      copy.querySelector("[role=status]").textContent = "Скопировано";
      clearTimeout(copy.copyTimer);
      copy.copyTimer = setTimeout(() => {
        copy.classList.remove("copied");
        copy.querySelector("[role=status]").textContent = "";
      }, 2400);
    } catch {
      copy.querySelector("[role=status]").textContent = "Не удалось скопировать";
    }
  }
  if (event.target.closest("[data-print]")) window.print();
});

for (const option of document.querySelectorAll("[data-scan-preference]")) {
  const key = "qrtrail-scan-" + option.dataset.scanPreference;
  const saved = localStorage.getItem(key);
  option.checked = saved === "1" || (saved === null && option.dataset.scanPreference === "hints");
  option.addEventListener("change", () => localStorage.setItem(key, option.checked ? "1" : "0"));
  option.disabled = false;
}
