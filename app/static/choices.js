// Progressive enhancement: the original select retains its name, options,
 // native validation and form serialization. The camera selector is excluded.
(() => {
  if (!window.HTMLDialogElement || !HTMLDialogElement.prototype.showModal) return;
  const selects = [...document.querySelectorAll("main select")].filter(
    select => !select.closest(".qr-reader, dialog") && !select.hasAttribute("data-native-select")
  );
  if (!selects.length) return;
  const dialog = document.createElement("dialog");
  dialog.id = "indigo-choice-dialog";
  dialog.className = "indigo-choice-dialog";
  dialog.setAttribute("aria-labelledby", "indigo-choice-title");
  const header = document.createElement("div");
  header.className = "choice-dialog-header";
  const title = document.createElement("h2");
  title.id = "indigo-choice-title";
  const close = document.createElement("button");
  close.type = "button";
  close.className = "choice-close";
  close.setAttribute("aria-label", "Закрыть список выбора");
  close.textContent = "×";
  header.append(title, close);
  const search = document.createElement("input");
  search.type = "search";
  search.className = "choice-search";
  search.placeholder = "Поиск по списку";
  search.setAttribute("aria-label", "Поиск по списку");
  search.autocomplete = "off";
  const list = document.createElement("div");
  list.className = "choice-options";
  list.setAttribute("role", "group");
  list.setAttribute("aria-labelledby", title.id);
  const footer = document.createElement("div");
  footer.className = "choice-dialog-footer";
  const count = document.createElement("span");
  count.className = "choice-count";
  count.setAttribute("aria-live", "polite");
  const apply = document.createElement("button");
  apply.type = "button";
  apply.textContent = "Применить";
  footer.append(count, apply);
  dialog.append(header, search, list, footer);
  document.body.append(dialog);

  const mobile = window.matchMedia("(max-width: 680px), (pointer: coarse)");
  let current = null;
  let draft = new Set();
  let originalSelection = [];
  let previousFocus = null;
  const records = [];
  let serial = 0;
  const selected = select => [...select.options].filter(option => option.selected);
  const disabled = option => option.disabled || Boolean(option.closest("optgroup")?.disabled);
  const normalized = value => String(value).toLocaleLowerCase("ru").replace(/ё/g, "е");
  function fieldLabel(select) {
    const label = select.labels?.[0];
    if (label) {
      // Ignore the option labels embedded in a wrapping label.
      const copy = label.cloneNode(true);
      copy.querySelectorAll("select, .choice-control").forEach(node => node.remove());
      const name = copy.textContent.trim();
      if (name) return name;
    }
    return select.getAttribute("aria-label") || "Выберите значение";
  }
  function sync(record) {
    const { select, trigger, value, message } = record;
    const values = selected(select).filter(option => option.value !== "" || !select.multiple);
    value.textContent = select.multiple
      ? (values.length ? "Выбрано: " + values.length : "Выберите варианты")
      : (values[0]?.label || "Выберите значение");
    trigger.disabled = select.matches(":disabled");
    trigger.setAttribute("aria-label", record.label + ": " + value.textContent);
    trigger.setAttribute("aria-invalid", String(select.getAttribute("aria-invalid") === "true" || message.dataset.invalid === "true"));
  }
  function clearInvalid(record) {
    if (record.select.validity.valid) {
      record.message.hidden = true;
      record.message.dataset.invalid = "false";
      record.select.removeAttribute("aria-invalid");
      sync(record);
    }
  }
  function positionDialog() {
    if (!current || !dialog.open) return;
    if (mobile.matches) {
      dialog.style.removeProperty("--choice-left");
      dialog.style.removeProperty("--choice-top");
      dialog.style.removeProperty("--choice-width");
      dialog.style.removeProperty("--choice-height");
      return;
    }
    const rect = current.trigger.getBoundingClientRect();
    const w = document.documentElement.clientWidth;
    const h = document.documentElement.clientHeight;
    const width = Math.min(Math.max(rect.width, 290), 460, w - 24);
    const below = h - rect.bottom - 12;
    const above = rect.top - 12;
    const downward = below >= Math.min(290, above);
    const room = Math.max(100, downward ? below : above);
    dialog.style.setProperty("--choice-left", Math.max(12, Math.min(rect.left, w - width - 12)) + "px");
    dialog.style.setProperty("--choice-width", width + "px");
    dialog.style.setProperty("--choice-height", Math.min(460, room) + "px");
    const measured = dialog.getBoundingClientRect().height;
    dialog.style.setProperty("--choice-top", Math.max(12, downward ? rect.bottom + 6 : rect.top - measured - 6) + "px");
  }
  function updateCount() { count.textContent = "Выбрано: " + draft.size; }
  function render() {
    if (!current) return;
    const { select } = current;
    const query = normalized(search.value.trim());
    const options = [...select.options].filter(option => !option.hidden &&
      !option.closest("optgroup")?.hidden && normalized(option.label).includes(query));
    const fragment = document.createDocumentFragment();
    let lastGroup = null;
    options.forEach(option => {
      const group = option.closest("optgroup");
      if (group && group !== lastGroup) {
        const heading = document.createElement("p");
        heading.className = "choice-option-group";
        heading.textContent = group.label;
        fragment.append(heading);
      }
      lastGroup = group;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "choice-option";
      button.disabled = disabled(option);
      button.setAttribute("aria-pressed", String(draft.has(option)));
      const label = document.createElement("span");
      label.textContent = option.label || "—";
      const check = document.createElement("span");
      check.className = "choice-check";
      check.setAttribute("aria-hidden", "true");
      check.textContent = "✓";
      button.append(label, check);
      button.addEventListener("click", () => {
        if (!current) return;
        if (select.multiple) {
          if (draft.has(option)) draft.delete(option);
          else draft.add(option);
          button.setAttribute("aria-pressed", String(draft.has(option)));
          updateCount();
        } else {
          draft = new Set([option]);
          commit();
        }
      });
      fragment.append(button);
    });
    if (!options.length) {
      const empty = document.createElement("p");
      empty.className = "choice-empty";
      empty.textContent = query ? "Ничего не найдено" : "Нет доступных вариантов";
      fragment.append(empty);
    }
    list.replaceChildren(fragment);
    updateCount();
    list.scrollTop = 0;
  }
  function commit() {
    if (!current) return;
    const record = current;
    const { select } = record;
    const before = originalSelection;
    if (select.multiple) {
      for (const option of select.options) {
        if (!disabled(option)) option.selected = draft.has(option);
      }
    } else {
      const option = [...draft][0];
      if (option && !disabled(option)) select.selectedIndex = option.index;
    }
    const after = selected(select);
    const changed = before.length !== after.length || before.some((option, i) => option !== after[i]);
    sync(record);
    clearInvalid(record);
    dialog.close();
    if (changed) {
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }
  function open(record) {
    if (record.select.matches(":disabled") || dialog.open) return;
    current = record;
    previousFocus = record.trigger;
    originalSelection = selected(record.select);
    draft = new Set(originalSelection);
    title.textContent = record.label;
    search.value = "";
    search.hidden = record.select.options.length < 8;
    footer.hidden = !record.select.multiple;
    dialog.classList.toggle("choice-multiple", record.select.multiple);
    render();
    record.trigger.setAttribute("aria-expanded", "true");
    dialog.showModal();
    document.documentElement.classList.add("choice-modal-open");
    positionDialog();
    close.focus({ preventScroll: true });
    const checked = list.querySelector('[aria-pressed="true"]');
    if (checked && checked.offsetTop > list.clientHeight) checked.scrollIntoView({block:"nearest"});
  }
  close.addEventListener("click", () => dialog.close());
  apply.addEventListener("click", commit);
  search.addEventListener("input", () => { render(); positionDialog(); });
  dialog.addEventListener("click", event => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  });
  dialog.addEventListener("close", () => {
    document.documentElement.classList.remove("choice-modal-open");
    if (current) current.trigger.setAttribute("aria-expanded", "false");
    current = null;
    draft.clear();
    previousFocus?.focus({ preventScroll: true });
    previousFocus = null;
  });
  dialog.addEventListener("keydown", event => {
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    if (event.target === search && !["ArrowDown", "ArrowUp"].includes(event.key)) return;
    const options = [...list.querySelectorAll("button:not(:disabled)")];
    if (!options.length) return;
    const index = options.indexOf(document.activeElement);
    const next = event.key === "Home" ? 0 : event.key === "End" ? options.length - 1
      : event.key === "ArrowDown" ? Math.min(options.length - 1, index + 1)
      : index < 0 ? options.length - 1 : Math.max(0, index - 1);
    event.preventDefault();
    options[next].focus();
  });
  window.addEventListener("resize", positionDialog);
  mobile.addEventListener?.("change", positionDialog);
  window.addEventListener("pagehide", () => { if (dialog.open) dialog.close(); });
  window.addEventListener("pageshow", () => records.forEach(sync));

  for (const select of selects) {
    if (!select.id) select.id = "indigo-select-" + (++serial);
    const label = fieldLabel(select);
    const labels = [...(select.labels || [])];
    const control = document.createElement("span");
    control.className = "choice-control";
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "choice-trigger";
    trigger.setAttribute("aria-haspopup", "dialog");
    trigger.setAttribute("aria-controls", dialog.id);
    trigger.setAttribute("aria-expanded", "false");
    const value = document.createElement("span");
    value.className = "choice-value";
    const arrow = document.createElement("span");
    arrow.className = "choice-chevron";
    arrow.setAttribute("aria-hidden", "true");
    trigger.append(value, arrow);
    const message = document.createElement("span");
    message.className = "choice-validation";
    message.id = select.id + "-choice-error";
    message.hidden = true;
    message.setAttribute("role", "alert");
    const describedBy = [select.getAttribute("aria-describedby"), message.id].filter(Boolean).join(" ");
    trigger.setAttribute("aria-describedby", describedBy);
    control.append(trigger, message);
    select.after(control);
    select.classList.add("choice-native");
    select.tabIndex = -1;
    select.setAttribute("aria-hidden", "true");
    const record = { select, label, trigger, value, message };
    records.push(record);
    sync(record);
    trigger.addEventListener("click", event => { event.preventDefault(); open(record); });
    for (const source of labels) {
      source.htmlFor = select.id;
      source.addEventListener("click", event => {
        if (event.target.closest("button, a, input, select, textarea")) return;
        event.preventDefault();
        if (!trigger.disabled) open(record);
      });
    }
    select.addEventListener("change", () => { sync(record); clearInvalid(record); });
    select.addEventListener("focus", () => trigger.focus({ preventScroll: true }));
    select.addEventListener("invalid", event => {
      event.preventDefault();
      message.textContent = select.validationMessage || "Выберите значение.";
      message.hidden = false;
      message.dataset.invalid = "true";
      sync(record);
      // Focus only the first invalid field, without jumping across a form.
      const first = select.form?.querySelector(":invalid");
      if (!first || first === select) trigger.focus();
    });
    select.form?.addEventListener("reset", () => setTimeout(() => { sync(record); clearInvalid(record); }, 0));
    // Keep disabled states in sync if another field controls availability.
    new MutationObserver(() => sync(record)).observe(select, { attributes: true, attributeFilter: ["disabled", "aria-invalid"] });
  }
})();
