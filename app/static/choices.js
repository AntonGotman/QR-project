// Progressive enhancement: every select retains its native value, name,
// validation and events. The popup stays inside the owning modal when needed.
(() => {
  if (!window.HTMLDialogElement || !HTMLDialogElement.prototype.show) return;
  const selects = [...document.querySelectorAll("main select")];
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
  close.setAttribute("aria-label", (window.uiText?.("Закрыть список выбора") ?? "Закрыть список выбора"));
  close.textContent = "×";
  header.append(title, close);
  const search = document.createElement("input");
  search.type = "search";
  search.className = "choice-search";
  search.placeholder = (window.uiText?.("Поиск по списку") ?? "Поиск по списку");
  search.setAttribute("aria-label", (window.uiText?.("Поиск по списку") ?? "Поиск по списку"));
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
  apply.textContent = (window.uiText?.("Применить") ?? "Применить");
  footer.append(count, apply);
  dialog.append(header, search, list, footer);
  document.body.append(dialog);

  const viewport = window.visualViewport;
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
    return select.getAttribute("aria-label") || (window.uiText?.("Выберите значение") ?? "Выберите значение");
  }
  function sync(record) {
    const { select, trigger, value, message } = record;
    const values = selected(select).filter(option => option.value !== "" || !select.multiple);
    value.textContent = select.multiple
      ? (values.length ? (window.uiText?.("Выбрано: ") ?? "Выбрано: ") + values.length : (window.uiText?.("Выберите варианты") ?? "Выберите варианты"))
      : (values[0]?.label || (window.uiText?.("Выберите значение") ?? "Выберите значение"));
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
    const rect = current.trigger.getBoundingClientRect();
    if (!current.trigger.getClientRects().length || current.select.matches(":disabled")) {
      closePopup(false);
      return;
    }
    const modal = current.select.closest("dialog");
    const bounds = modal?.getBoundingClientRect();
    const vx = viewport?.offsetLeft || 0;
    const vy = viewport?.offsetTop || 0;
    const vw = viewport?.width || document.documentElement.clientWidth;
    const vh = viewport?.height || document.documentElement.clientHeight;
    const leftEdge = Math.max(vx, bounds?.left ?? vx);
    const topEdge = Math.max(vy, bounds?.top ?? vy);
    const rightEdge = Math.min(vx + vw, bounds?.right ?? vx + vw);
    const bottomEdge = Math.min(vy + vh, bounds?.bottom ?? vy + vh);
    const w = rightEdge - leftEdge;
    if (rect.bottom < topEdge || rect.top > bottomEdge || rect.right < leftEdge || rect.left > leftEdge + w) {
      closePopup(false);
      return;
    }
    // Compact camera controls may be narrower than the lens name.
    const preferredWidth = modal?.classList.contains("qr-camera-dialog") ? Math.max(210, rect.width) : rect.width;
    const width = Math.max(1, Math.min(preferredWidth, w - 16));
    const below = bottomEdge - rect.bottom - 10;
    const above = rect.top - topEdge - 10;
    const desired = Math.min(340, list.scrollHeight + (search.hidden ? 0 : 56) + (footer.hidden ? 0 : 62) + 12);
    const downward = below >= desired || below >= above;
    const room = Math.max(0, downward ? below : above);
    dialog.style.setProperty("--choice-left", Math.max(leftEdge + 8, Math.min(rect.left, leftEdge + w - width - 8)) + "px");
    dialog.style.setProperty("--choice-width", width + "px");
    dialog.style.setProperty("--choice-height", Math.min(340, room) + "px");
    const measured = dialog.getBoundingClientRect().height;
    dialog.style.setProperty("--choice-top", Math.max(topEdge + 4, downward ? rect.bottom + 4 : rect.top - measured - 4) + "px");
  }
  function updateCount() { count.textContent = (window.uiText?.("Выбрано: ") ?? "Выбрано: ") + draft.size; }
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
      empty.textContent = query ? (window.uiText?.("Ничего не найдено") ?? "Ничего не найдено") : (window.uiText?.("Нет доступных вариантов") ?? "Нет доступных вариантов");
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
    closePopup(true);
    if (changed) {
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }
  function open(record) {
    if (record.select.matches(":disabled")) return;
    if (dialog.open && current === record) { closePopup(true); return; }
    if (dialog.open) closePopup(false);
    current = record;
    const owner = record.select.closest("dialog");
    (owner || document.body).append(dialog);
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
    // A non-modal anchored popup needs no UA autofocus or focus restoration.
    // show() can scroll a focused option or search input into view on mobile.
    dialog.setAttribute("open", "");
    positionDialog();
    if (dialog.open) record.trigger.focus({ preventScroll: true });
    const checked = list.querySelector('[aria-pressed="true"]');
    if (checked && checked.offsetTop > list.clientHeight) list.scrollTop = checked.offsetTop - list.offsetTop;
  }
  function closePopup(restoreFocus = false) {
    if (!dialog.open) return;
    const record = current;
    current = null;
    previousFocus = null;
    draft.clear();
    record?.trigger.setAttribute("aria-expanded", "false");
    dialog.removeAttribute("open");
    document.body.append(dialog);
    if (restoreFocus && record?.trigger.getClientRects().length) record.trigger.focus({ preventScroll: true });
  }
  close.addEventListener("click", () => closePopup(true));
  apply.addEventListener("click", commit);
  search.addEventListener("input", () => { render(); positionDialog(); });
  document.addEventListener("pointerdown", event => {
    if (dialog.open && !dialog.contains(event.target) && !current?.trigger.contains(event.target)) closePopup(false);
  }, true);
  document.addEventListener("focusin", event => {
    if (dialog.open && !dialog.contains(event.target) && !current?.trigger.contains(event.target)) closePopup(false);
  });
  document.addEventListener("keydown", event => {
    if (!dialog.open || !current) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      closePopup(true);
      return;
    }
    if (!dialog.contains(event.target) && !current.trigger.contains(event.target)) return;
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
  let pendingPosition = 0;
  function schedulePosition() {
    if (!dialog.open || pendingPosition) return;
    pendingPosition = requestAnimationFrame(() => { pendingPosition = 0; positionDialog(); });
  }
  window.addEventListener("resize", schedulePosition);
  window.addEventListener("scroll", event => { if (!dialog.contains(event.target)) schedulePosition(); }, true);
  viewport?.addEventListener("resize", schedulePosition);
  viewport?.addEventListener("scroll", schedulePosition);
  window.addEventListener("pagehide", () => closePopup(false));
  window.addEventListener("pageshow", () => records.forEach(sync));
  document.addEventListener("DOMContentLoaded", () => records.forEach(sync));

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
    trigger.addEventListener("keydown", event => {
      if (["ArrowDown", "ArrowUp"].includes(event.key) && !dialog.open) {
        event.preventDefault(); event.stopPropagation(); open(record);
        if (dialog.open) list.querySelector("button:not(:disabled)")?.focus({preventScroll:true});
      } else if (event.key === "Tab" && dialog.open && current === record && !event.shiftKey) {
        const target = search.hidden ? list.querySelector("button:not(:disabled)") : search;
        if (target) { event.preventDefault(); target.focus({preventScroll:true}); }
      }
    });
    for (const source of labels) {
      source.htmlFor = select.id;
      source.addEventListener("click", event => {
        if (event.target.closest("button, a, input, select, textarea")) return;
        event.preventDefault();
        if (!trigger.disabled) open(record);
      });
    }
    select.addEventListener("change", () => { sync(record); clearInvalid(record); });
    select.addEventListener("indigo:refresh", () => sync(record));
    const owner = select.closest("dialog");
    owner?.addEventListener("close", () => { if (current === record) closePopup(false); });
    select.addEventListener("focus", () => trigger.focus({ preventScroll: true }));
    select.addEventListener("invalid", event => {
      event.preventDefault();
      message.textContent = select.validationMessage || (window.uiText?.("Выберите значение.") ?? "Выберите значение.");
      message.hidden = false;
      message.dataset.invalid = "true";
      sync(record);
      // Focus only the first invalid field, without jumping across a form.
      const first = select.form?.querySelector(":invalid");
      if (!first || first === select) trigger.focus();
    });
    select.form?.addEventListener("reset", () => setTimeout(() => { sync(record); clearInvalid(record); }, 0));
    // The scanner populates its lens options dynamically; observe the real
    // select, rather than copying or changing any camera-selection logic.
    new MutationObserver(() => {
      sync(record);
      if (current !== record) return;
      if (select.matches(":disabled") || !trigger.getClientRects().length) {
        closePopup(false);
      } else {
        originalSelection = selected(select);
        draft = new Set(originalSelection);
        render();
        positionDialog();
      }
    }).observe(select, { attributes: true, childList: true, subtree: true,
      characterData: true, attributeFilter: ["disabled", "aria-invalid", "selected", "label", "hidden", "value"] });
    if (owner) {
      new MutationObserver(() => {
        if (current === record && (!owner.open || owner.hidden)) closePopup(false);
      }).observe(owner, {attributes:true, attributeFilter:["open","hidden"]});
    }
  }
})();
