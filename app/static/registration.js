// Django remains authoritative. Only clear errors whose conditions can be
// rechecked locally; uniqueness and password similarity are server-validated.
const registration = document.querySelector("#registration-form");
if (registration) {
  function refresh(input) {
    if (!input?.id) return;
    const list = document.getElementById(input.id + "_error");
    if (!list) return;
    const canonical = input.value.trim().normalize("NFKC").toLowerCase();
    for (const error of list.querySelectorAll("li")) {
      let resolved = false;
      switch (error.dataset.code) {
        case "required":
          resolved = input.type === "password" ? input.value.length > 0 : !!input.value.trim();
          break;
        case "invalid_name":
          resolved = /^[А-Яа-яЁёA-Za-z]+(?:[ ’'-][А-Яа-яЁёA-Za-z]+)*$/u.test(input.value.trim());
          break;
        case "username_too_short":
          resolved = [...canonical].length >= 4;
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
        case "password_mismatch":
          resolved = !!input.value && input.value === registration.elements.password.value;
          break;
      }
      error.hidden = resolved;
    }
    const hasErrors = !!list.querySelector("li:not([hidden])");
    list.hidden = !hasErrors;
    input.setAttribute("aria-invalid", String(hasErrors));
  }
  registration.querySelector('[aria-invalid="true"]')?.focus({preventScroll: true});
  registration.addEventListener("input", ({target: input}) => {
    refresh(input);
    if (input.name === "password") refresh(registration.elements.password_confirmation);
  });
}
