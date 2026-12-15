// Runs before first paint so the saved theme applies without a flash.
// Kept in its own file because the Content-Security-Policy forbids inline script.
(function () {
  "use strict";
  try {
    var saved = window.localStorage.getItem("ailab-theme");
    if (saved === "light" || saved === "dark") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  } catch (err) {
    // Storage can be unavailable (private mode); the OS preference still applies.
  }
})();
