const form = document.querySelector("#movement");
const button = form.querySelector("button");
const statusText = document.querySelector("#outcome");

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (button.disabled) return;
  button.disabled = true;
  button.classList.add("is-loading");
  button.setAttribute("aria-busy", "true");
  statusText.textContent = (window.uiText?.("Сохраняем операцию…") ?? "Сохраняем операцию…");
  try {
    const response = await fetch(location.href, {
      method: "POST", body: new FormData(form), signal: AbortSignal.timeout(15000)
    });
    if (response.redirected) {
      location.replace(response.url);
      return;
    }
    if (response.status === 409 || response.status === 403) {
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      statusText.textContent = page.querySelector("[role=alert]")?.textContent || (window.uiText?.("Доступ или состояние предмета изменились.") ?? "Доступ или состояние предмета изменились.");
    } else {
      throw new Error("outcome unknown");
    }
  } catch {
    statusText.textContent = (window.uiText?.("Ответ не получен. Проверьте результат или повторите подтверждение этой же операции.") ?? "Ответ не получен. Проверьте результат или повторите подтверждение этой же операции.");
  }
  button.disabled = false;
  button.classList.remove("is-loading");
  button.removeAttribute("aria-busy");
});
