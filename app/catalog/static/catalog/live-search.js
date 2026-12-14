const form = document.querySelector("#catalog-search");
const results = document.querySelector("#catalog-results");
const filterLabel = document.querySelector("#catalog-filter-toggle span");

function showCategory() {
  const category = form.elements.category;
  filterLabel.textContent = category.value ? "Фильтры · " + category.selectedOptions[0].text : "Фильтры";
}

showCategory();
form.elements.category.addEventListener("change", showCategory);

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
    if (actions) actions.replaceChildren(...documentCopy.querySelector(".catalog-actions").childNodes);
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
form.elements.place.addEventListener("change", updateScope);
updateScope();
form.addEventListener("submit", () => {
  clearTimeout(delay);
  pending?.abort();
});
