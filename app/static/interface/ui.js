const navigationDrawer = document.querySelector("#navigation-drawer");
if (navigationDrawer) {
  const opener = document.querySelector("#navigation-open");
  let closeTimer;
  function closeDrawer(destination) {
    if (!navigationDrawer.open || closeTimer) return;
    navigationDrawer.classList.remove("drawer-visible");
    closeTimer = setTimeout(() => {
      navigationDrawer.close();
      if (destination) location.assign(destination);
    }, matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 245);
  }
  opener.addEventListener("click", () => {
    navigationDrawer.showModal();
    navigationDrawer.getBoundingClientRect();
    navigationDrawer.classList.add("drawer-visible");
    opener.setAttribute("aria-expanded", "true");
    document.querySelector("#navigation-close").focus();
  });
  document.querySelector("#navigation-close").addEventListener("click", () => closeDrawer());
  navigationDrawer.addEventListener("close", () => {
    clearTimeout(closeTimer);
    closeTimer = null;
    navigationDrawer.classList.remove("drawer-visible");
    opener.setAttribute("aria-expanded", "false");
    if (opener.getClientRects().length) opener.focus();
  });
  navigationDrawer.addEventListener("click", (event) => {
    const link = event.target.closest("a[href]");
    if (link && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      closeDrawer(link.href);
    }
    if (event.target !== navigationDrawer) return;
    const rect = navigationDrawer.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right) closeDrawer();
  });
  navigationDrawer.addEventListener("cancel", event => {
    event.preventDefault();
    closeDrawer();
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted && navigationDrawer.open) navigationDrawer.close();
  });
  matchMedia("(min-width: 821px)").addEventListener("change", (event) => {
    if (event.matches && navigationDrawer.open) navigationDrawer.close();
  });
}

const systemTheme = matchMedia("(prefers-color-scheme: dark)");
function applyTheme(theme) {
  const effective = theme === "system" ? (systemTheme.matches ? "dark" : "light") : theme;
  document.documentElement.dataset.theme = effective;
  document.querySelector('meta[name="theme-color"]').content = effective === "dark" ? "#171625" : "#f5f4fa";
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
