const systemTheme = matchMedia("(prefers-color-scheme: dark)");
function applyTheme(theme) {
  const effective = theme === "system" ? (systemTheme.matches ? "dark" : "light") : theme;
  document.documentElement.dataset.theme = effective;
  document.querySelector('meta[name="theme-color"]').content = effective === "dark" ? "#171625" : "#f5f4fa";
}
function selectedTheme() {
  try {
    const theme = localStorage.getItem("qrtrail-theme");
    return ["light", "dark", "system"].includes(theme) ? theme : "light";
  } catch {
    return "light";
  }
}

applyTheme(selectedTheme());
systemTheme.addEventListener("change", () => {
  if (selectedTheme() === "system") applyTheme("system");
});
