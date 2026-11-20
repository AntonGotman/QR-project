const tokenField = document.querySelector('[name="token"]');
if (location.hash.length > 1) {
  tokenField.value = location.hash.slice(1);
  history.replaceState(null, "", location.pathname);
}
