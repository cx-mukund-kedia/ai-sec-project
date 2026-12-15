// Small progressive enhancements. Every page works without this file.
(function () {
  "use strict";

  function currentTheme() {
    var explicit = document.documentElement.getAttribute("data-theme");
    if (explicit) {
      return explicit;
    }
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function describe(button) {
    var theme = currentTheme();
    button.textContent = theme === "dark" ? "Use light theme" : "Use dark theme";
    button.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
  }

  var toggle = document.getElementById("theme-toggle");
  if (toggle) {
    describe(toggle);
    toggle.addEventListener("click", function () {
      var next = currentTheme() === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try {
        window.localStorage.setItem("ailab-theme", next);
      } catch (err) {
        // Not being able to remember the choice is not worth an error.
      }
      describe(toggle);
    });
  }
})();
