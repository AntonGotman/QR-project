(() => {
  const form = document.getElementById("record-editor");
  if (!form) return;
  const fields = form.querySelector("[data-placement-fields]");
  const modes = [...form.querySelectorAll('input[name="mode"]')];
  if (fields && modes.length) {
    function syncPlacement() {
      const selected = modes.find(input => input.checked)?.value;
      const show = selected !== "any" || fields.hasAttribute("data-has-errors");
      fields.hidden = !show;
      for (const select of fields.querySelectorAll("select")) {
        select.disabled = !show;
        select.dispatchEvent(new Event("indigo:refresh"));
      }
    }
    modes.forEach(input => input.addEventListener("change", () => {
      fields.removeAttribute("data-has-errors");
      syncPlacement();
    }));
    syncPlacement();
  }
  const types = form.querySelector("[data-place-type]");
  if (types) {
    const picker = types.querySelector("[data-type-picker]");
    const select = picker?.querySelector("select");
    const wrapper = types.querySelector("[data-type-input]");
    const input = wrapper?.querySelector('input[name="type_name"]');
    if (picker && select && wrapper && input && select.options.length > 1) {
      const matches = [...select.options].some(o => o.value && o.value === input.value);
      if (matches && !types.hasAttribute("data-type-error")) select.value = input.value;
      function syncType() {
        wrapper.hidden = !!select.value && !types.hasAttribute("data-type-error");
      }
      picker.hidden = false;
      select.dispatchEvent(new Event("indigo:refresh"));
      select.addEventListener("change", () => {
        input.value = select.value || "";
        input.removeAttribute("aria-invalid");
        types.removeAttribute("data-type-error");
        syncType();
        if (!select.value) input.focus();
      });
      // A matching existing type already satisfies the required text field.
      syncType();
    }
  }
})();
