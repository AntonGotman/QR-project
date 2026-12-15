function anchorPanel(trigger, panel, list, closePanel) {
  const compact = panel.hasAttribute("popover");
  function positionPanel() {
    if (compact ? !panel.matches(":popover-open") : !panel.open) return;
    const rect = trigger.getBoundingClientRect();
    const viewport = window.visualViewport;
    const left = viewport?.offsetLeft ?? 0;
    const top = viewport?.offsetTop ?? 0;
    const width = viewport?.width ?? innerWidth;
    const bottom = top + (viewport?.height ?? innerHeight);
    if (!rect.width || rect.bottom < top || rect.top > bottom) {
      closePanel(false);
      return;
    }
    const panelWidth = Math.min(compact ? 212 : Math.max(rect.width, 250), width - 16);
    const below = bottom - rect.bottom - 12;
    const above = rect.top - top - 12;
    const desired = Math.min(340, list.scrollHeight + (panel.querySelector("input") ? 64 : 10));
    const opensBelow = below >= desired || below >= above;
    panel.style.width = panelWidth + "px";
    panel.style.left = Math.min(Math.max(rect.left, left + 8), left + width - panelWidth - 8) + "px";
    panel.style.maxHeight = Math.min(340, Math.max(0, opensBelow ? below : above)) + "px";
    panel.style.top = (opensBelow ? rect.bottom + 5 : rect.top - panel.offsetHeight - 5) + "px";
  }

  window.addEventListener("scroll", positionPanel, true);
  window.addEventListener("resize", positionPanel);
  window.visualViewport?.addEventListener("resize", positionPanel);
  return positionPanel;
}

function enhanceChoice(select) {
  const field = select.parentElement;
  const label = select.labels[0];
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.id = `${select.id}-button`;
  trigger.className = "catalog-choice";
  const caption = document.createElement("span");
  trigger.append(caption);
  if (select.getAttribute("aria-invalid") === "true") trigger.setAttribute("aria-invalid", "true");
  trigger.setAttribute("aria-expanded", "false");

  const panel = document.createElement("dialog");
  panel.id = `${select.id}-choices`;
  panel.className = "catalog-choice-panel";
  trigger.setAttribute("aria-haspopup", "dialog");
  panel.setAttribute("aria-label", label?.textContent.replace(/:$/, "") || select.getAttribute("aria-label"));
  trigger.setAttribute("aria-controls", panel.id);

  const list = document.createElement("div");
  list.className = "catalog-choice-list";
  let options;
  function createOption(option) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = option.text;
    if (option.dataset.child) button.classList.add("subcategory");
    button.setAttribute("aria-label", option.text);
    button.addEventListener("click", () => {
      select.value = option.value;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      updateSelection();
      closePanel(true);
    });
    list.append(button);
    return { option, button };
  }

  function refreshOptions() {
    list.replaceChildren();
    options = Array.from(select.options, createOption);
    updateSelection();
  }

  const search = document.createElement("input");
  const category = select.name === "category";
  if (select.name === "place" || select.hasAttribute("data-place") || category) {
    search.type = "search";
    search.placeholder = category ? "Найти категорию" : "Найти место";
    search.setAttribute("aria-label", search.placeholder + " в списке");
    const empty = document.createElement("p");
    empty.textContent = category ? "Категорий не найдено" : "Мест не найдено";
    empty.setAttribute("role", "status");
    empty.hidden = true;
    search.addEventListener("input", () => {
      const query = search.value.trim().toLocaleLowerCase("ru");
      for (const { button } of options) {
        button.hidden = !button.textContent.toLocaleLowerCase("ru").includes(query);
      }
      empty.hidden = options.some(({ button }) => !button.hidden);
    });
    panel.append(search, list, empty);
  } else {
    panel.append(list);
  }

  function updateSelection() {
    trigger.disabled = select.disabled || !options.length;
    caption.textContent = select.selectedOptions[0]?.text || panel.getAttribute("aria-label");
    trigger.setAttribute("aria-label", `${panel.getAttribute("aria-label")}: ${trigger.textContent}`);
    for (const { option, button } of options) {
      button.setAttribute("aria-pressed", String(option.selected));
    }
  }

  function closePanel(restoreFocus) {
    panel.close();
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus();
  }

  const positionPanel = anchorPanel(trigger, panel, list, closePanel);
  trigger.addEventListener("click", () => {
    if (panel.open) {
      closePanel(true);
      return;
    }
    search.value = "";
    if (search.isConnected) search.dispatchEvent(new Event("input"));
    panel.show();
    positionPanel();
    trigger.setAttribute("aria-expanded", "true");
    const selected = options.find(({ option }) => option.selected);
    const focusTarget = search.isConnected ? search : (selected ?? options[0]).button;
    focusTarget.focus();
  });
  field.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && panel.open) {
      event.preventDefault();
      closePanel(true);
    }
    if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      if (!panel.open) {
        trigger.click();
        return;
      }
      const visible = options.map(({ button }) => button).filter(button => !button.hidden);
      const index = visible.indexOf(document.activeElement);
      if (event.key === "Home") visible[0]?.focus();
      if (event.key === "End") visible.at(-1)?.focus();
      if (event.key === "ArrowDown") visible[Math.min(visible.length - 1, index + 1)]?.focus();
      if (event.key === "ArrowUp") visible[Math.max(0, index - 1)]?.focus();
    }
    if (event.key === "Enter" && event.target === search) event.preventDefault();
  });
  field.addEventListener("focusout", (event) => {
    if (!field.contains(event.relatedTarget)) closePanel(false);
  });
  document.addEventListener("pointerdown", (event) => {
    if (!field.contains(event.target)) closePanel(false);
  });

  select.hidden = true;
  if (label) label.htmlFor = trigger.id;
  select.after(trigger, panel);
  refreshOptions();
  if (select.hasAttribute("data-dynamic-choice")) {
    // Camera devices and their labels become available only after permission.
    const observer = new MutationObserver(changes => {
      if (changes.some(change => change.type === "childList")) refreshOptions();
      else updateSelection();
      if (trigger.disabled && panel.open) closePanel(false);
    });
    observer.observe(select, { childList: true, attributeFilter: ["disabled"] });
  }
}

for (const select of document.querySelectorAll(".catalog-filters select, #interface-theme, #user-role, #user-status, #id_category, #id_parent, [data-dynamic-choice]")) {
  enhanceChoice(select);
}

const addMenu = document.querySelector("#add-menu");
if (addMenu) {
  const trigger = document.querySelector('[popovertarget="add-menu"]');
  const list = addMenu.querySelector(".catalog-choice-list");
  const positionMenu = anchorPanel(trigger, addMenu, list, () => addMenu.hidePopover());
  addMenu.addEventListener("toggle", positionMenu);
}
