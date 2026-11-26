const form = document.querySelector("#link-check");
form.elements.token.value = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
form.requestSubmit();
