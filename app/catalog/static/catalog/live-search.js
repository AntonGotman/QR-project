const form = document.querySelector("#catalog-search");
const results = document.querySelector("#catalog-results");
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
for (const select of form.querySelectorAll("select")) select.addEventListener("change", queueSearch);
form.addEventListener("submit", () => {
  clearTimeout(delay);
  pending?.abort();
});
