const form = document.querySelector("#catalog-search");
const results = document.querySelector("#catalog-results");
const filterLabel = document.querySelector("#catalog-filter-toggle span");

function showCategory() {
  const category = form.elements.category;
  filterLabel.textContent = category.value ? "Фильтры · " + category.selectedOptions[0].text : "Фильтры";
}

if (form.elements.category) {
  showCategory();
  form.elements.category.addEventListener("change", showCategory);
}

let pending;
let delay;

async function refreshResults() {
  const url = new URL(form.action);
  for (const [key, value] of new FormData(form)) {
    if (value) url.searchParams.set(key, value);
  }
  const controller = new AbortController();
  pending = controller;
  try {
    const response = await fetch(url, { signal: controller.signal });
    if (!response.ok || response.redirected) {
      location.assign(response.url);
      return;
    }
    const documentCopy = new DOMParser().parseFromString(await response.text(), "text/html");
    const next = documentCopy.querySelector("#catalog-results");
    if (controller.signal.aborted || !next) return;
    results.replaceChildren(...next.childNodes);
    const actions = document.querySelector(".catalog-actions");
    if (actions) {
      // Keep the open menu and keyboard focus while updating the return filters.
      const query = documentCopy.querySelector(".catalog-actions a").search;
      for (const link of actions.querySelectorAll("a")) link.search = query;
    }
    history.replaceState(null, "", url);
  } catch (error) {
    if (error.name !== "AbortError") form.requestSubmit();
  }
}

function queueSearch(event) {
  clearTimeout(delay);
  pending?.abort();
  delay = setTimeout(refreshResults, event.type === "input" ? 180 : 0);
}

form.elements.q.addEventListener("input", queueSearch);
for (const field of form.querySelectorAll("select, [name=direct]")) field.addEventListener("change", queueSearch);
function updateScope() {
  const direct = form.elements.direct;
  direct.closest("label").hidden = !form.elements.place.value;
  if (!form.elements.place.value) direct.checked = false;
}
if (form.elements.place) {
  form.elements.place.addEventListener("change", updateScope);
  updateScope();
}
form.addEventListener("submit", () => {
  clearTimeout(delay);
  pending?.abort();
});

// Keep initials visible when an avatar fails, including after a live search.
results.addEventListener("error", (event) => {
  if (event.target.matches(".user-row .avatar img")) event.target.remove();
}, true);
for (const avatar of results.querySelectorAll(".user-row .avatar img")) {
  if (avatar.complete && !avatar.naturalWidth) avatar.remove();
}
