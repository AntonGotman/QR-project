(() => {
  const form = document.getElementById("catalog-delete-form");
  const toggle = document.getElementById("catalog-select-toggle");
  const bar = document.getElementById("catalog-selection-bar");
  if (!form || !toggle || !bar) return;
  const all = document.getElementById("catalog-select-all");
  const count = document.getElementById("catalog-selected-count");
  const submit = document.getElementById("catalog-delete-selected");
  const cancel = document.getElementById("catalog-selection-cancel");
  const checks = [...form.querySelectorAll('input[name="items"]')];
  if (!checks.length) return;
  let active = false;
  const sync = () => {
    const n = checks.filter(c=>c.checked).length;
    count.textContent = String(n);
    all.checked = n === checks.length;
    all.indeterminate = n > 0 && n < checks.length;
    submit.disabled = !n;
    for (const check of checks) check.closest(".catalog-select-entry").classList.toggle("selected", active && check.checked);
  };
  function mode(on) {
    active = on; bar.hidden = !on;
    toggle.setAttribute("aria-pressed", String(on));
    form.classList.toggle("selection-active", on);
    for (const check of checks) {
      check.checked = false; check.disabled = !on;
      check.closest("label").hidden = !on;
    }
    sync();
  }
  toggle.hidden=false;
  toggle.addEventListener("click",()=>mode(!active));
  cancel.addEventListener("click",()=>{mode(false);toggle.focus();});
  all.addEventListener("change",()=>{checks.forEach(c=>c.checked=all.checked);sync();});
  for (const check of checks) {
    check.addEventListener("change",sync);
    check.closest(".catalog-select-entry").querySelector("a.item-row").addEventListener("click",event=>{
      if (!active || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault(); check.checked=!check.checked;sync();
    });
  }
  form.addEventListener("submit",event=>{if(!active || !checks.some(c=>c.checked))event.preventDefault();});
  mode(false);
})();
