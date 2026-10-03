// Applies the theme kept on the Device before the first paint, so that a dark page never flashes
// white (the content security policy allows no inline script). The same key as src/lib/theme.ts.
(function () {
  var theme = "auto";
  try {
    theme = localStorage.getItem("nebula-theme") || "auto";
  } catch (error) {}
  var dark = theme === "dark" || (theme === "auto" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
})();
