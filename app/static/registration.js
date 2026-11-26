// Django validates the complete form on every submission. While editing, retire
// field errors whose original condition the browser can verify locally.
const registration = document.querySelector("#registration-form");
registration.querySelector('[aria-invalid="true"]')?.focus();

registration.addEventListener("input", ({target: input}) => {
  const list = document.getElementById(input.id + "_error");
  if (!list) return;
  for (const error of list.querySelectorAll("li")) {
    let resolved = false;
    switch (error.dataset.code) {
      case "required":
        resolved = input.type === "password" ? input.value.length > 0 : !!input.value.trim();
        break;
      case "invalid":
        resolved = input.type === "email" && !!input.value && input.validity.valid &&
          /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(input.value);
        break;
      case "password_too_short":
        resolved = [...input.value].length >= Number(input.dataset.minLength);
        break;
      case "password_entirely_numeric":
        resolved = !!input.value && /[^\p{Number}]/u.test(input.value);
        break;
    }
    error.hidden = resolved;
  }
  const hasErrors = !!list.querySelector("li:not([hidden])");
  list.hidden = !hasErrors;
  input.setAttribute("aria-invalid", String(hasErrors));
});
