(() => {
  const form = document.getElementById("catalog-form");
  if (!form) return;
  const filters = document.getElementById("catalog-filters");
  const wide = window.matchMedia("(min-width: 681px)");
  function syncFilters() { filters.open = wide.matches; }
  syncFilters();
  if (wide.addEventListener) wide.addEventListener("change", syncFilters);
  else wide.addListener(syncFilters);
  const items = document.getElementById("catalog-items");
  const layout = document.getElementById("catalog-layout");
  const buttons = [...document.querySelectorAll("[data-layout]")];
  function selectLayout(value) {
    layout.value = value;
    items?.classList.toggle("item-grid-view", value === "grid");
    buttons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.layout === value)));
    try {
      const url = new URL(location.href);
      if (value === "list") url.searchParams.delete("layout");
      else url.searchParams.set("layout", value);
      history.replaceState(history.state, "", url);
      window.dispatchEvent(new Event("catalog-location-change"));
      document.querySelectorAll(".pagination a, .filter-chips a").forEach(link => {
        const target = new URL(link.href); target.searchParams.set("layout", value); link.href = target.href;
      });
    } catch {}
  }
  buttons.forEach(button => button.addEventListener("click", () => selectLayout(button.dataset.layout)));
  document.getElementById("catalog-sort").addEventListener("change", () => form.requestSubmit());
})();
