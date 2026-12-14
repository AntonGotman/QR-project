function enhanceCatalogSelect(select) {
  const field = select.parentElement;
  const label = select.labels[0];
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.id = `${select.id}-button`;
  trigger.className = "catalog-choice";
  trigger.setAttribute("aria-expanded", "false");

  const panel = document.createElement("div");
  panel.id = `${select.id}-choices`;
  panel.className = "catalog-choice-panel";
  panel.setAttribute("role", "group");
  panel.setAttribute("aria-label", label.textContent.replace(/:$/, ""));
  panel.hidden = true;
  trigger.setAttribute("aria-controls", panel.id);

  const list = document.createElement("div");
  list.className = "catalog-choice-list";
  const options = Array.from(select.options, (option) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = option.text;
    button.addEventListener("click", () => {
      select.value = option.value;
      updateSelection();
      closePanel(true);
    });
    list.append(button);
    return { option, button };
  });

  const search = document.createElement("input");
  if (select.name === "place") {
    search.type = "search";
    search.placeholder = "Найти место";
    search.setAttribute("aria-label", "Найти место в списке");
    const empty = document.createElement("p");
    empty.textContent = "Мест не найдено";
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
    trigger.textContent = select.selectedOptions[0].text;
    trigger.setAttribute("aria-label", `${panel.getAttribute("aria-label")}: ${trigger.textContent}`);
    for (const { option, button } of options) {
      button.setAttribute("aria-pressed", String(option.selected));
    }
  }

  function closePanel(restoreFocus) {
    panel.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus();
  }

  trigger.addEventListener("click", () => {
    if (!panel.hidden) {
      closePanel(true);
      return;
    }
    panel.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    const selected = options.find(({ option }) => option.selected);
    (search.isConnected ? search : selected.button).focus();
  });
  field.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !panel.hidden) {
      event.preventDefault();
      closePanel(true);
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
  label.htmlFor = trigger.id;
  select.after(trigger, panel);
  updateSelection();
}

for (const select of document.querySelectorAll(".catalog-filters select")) {
  enhanceCatalogSelect(select);
}
